# API

In development, interactive documentation is at `/api/docs` on the API (http://localhost:8000/api/docs). It is switched off in production.

## Send enquiries from your website

Create a form key under **Integrations > Website form**. Other websites can call only this endpoint.

```http
POST /api/public/enquiries
Content-Type: application/json
X-Form-Key: pk_live_...
Idempotency-Key: a new UUID for each enquiry
```

```json
{
  "name": "Rahul Sharma",
  "email": "rahul@example.com",
  "phone": "+91 98765 43210",
  "message": "I am looking for a 2BHK apartment in Vadodara.",
  "service": "Apartment purchase",
  "budget": "Around ₹45 lakh",
  "location": "Vadodara",
  "preferred_contact_time": "Weekdays after 11 am",
  "consent_to_call": true
}
```

- `name`, `message`, and a `phone` or an `email` are required.
- `consent_to_call` defaults to `false`. Send `true` only if the customer ticked a box that says an AI assistant may call. Leave the box unticked by default.
- `website` is a trap for bots. If you add it as a hidden field, leave it empty.
- Retry with the same `Idempotency-Key` and the enquiry is stored once.

| Status | Meaning |
| --- | --- |
| 202 | `{"received": true}`. It never says whether the customer already exists |
| 401 | Unknown or revoked form key |
| 403 | The website is not on the key's allowed list |
| 422 | Invalid. `fields` names each problem |
| 429 | Too many requests. The limits are 10 a minute per visitor and 60 a minute per key |

The form key is visible in your page's source. It can only create enquiries.

## Conventions for the app's own API

- There is no sign-in. Every request acts as the owner, so limit who can reach the API.
- Send `X-Workspace-Id` with every workspace request. `GET /api/me` lists your workspaces.
- Send `X-Requested-With: pickup` with every write.
- Errors look like `{"detail": "...", "fields": {"phone": "..."}}`. `fields` appears for validation errors only.
- The role column shows what an endpoint would need if you add accounts later. The owner has them all.

## Endpoints

### Account and workspace

| Endpoint | Role | Purpose |
| --- | --- | --- |
| `GET /api/me` | None | Owner and workspaces |
| `PATCH /api/me` | None | Change your name |
| `GET /api/workspace` | Viewer | Settings and members |
| `PATCH /api/workspace` | Admin | Change the name or settings |
| `POST /api/workspace/members` | Admin | Add a person |
| `GET /api/status` | Viewer | What is connected and running |
| `GET /api/overview` | Viewer | Dashboard figures for the last `days` (1 is today), next to the period before |

### Try-it box

`POST /api/playground` with `{"message": "..."}` (10 to 1,500 characters) reads one message with the server's AI key and the real rules, and saves nothing. It needs no workspace header. It answers 409 without a key, 429 above 6 a minute per address or 200 a day, and 503 when the AI fails.

### Leads

| Endpoint | Role | Purpose |
| --- | --- | --- |
| `GET /api/enquiries/form` | Viewer | Form configuration and consent wording |
| `POST /api/enquiries` | Agent | Submit the workspace form. Needs `Idempotency-Key` |
| `GET /api/leads` | Viewer | List. Parameters: `filter`, `q`, `days`, `day`, `limit`, `offset` |
| `GET /api/leads/{id}` | Viewer | Lead with analysis, history, calls and handovers |
| `PATCH /api/leads/{id}` | Agent | Edit details, status or owner |
| `DELETE /api/leads/{id}` | Agent | Hide the lead (soft delete) |
| `POST /api/leads/{id}/consent` | Agent | Record consent the customer gave |
| `POST /api/leads/{id}/opt-out` | Agent | Never call this number |
| `POST /api/leads/{id}/call` | Agent | Request an AI call. Every calling rule still applies |
| `POST /api/leads/{id}/follow-ups` | Agent | Schedule a follow-up |

Values for `filter`: `all`, `hot`, `warm`, `cold`, `needs_review`, `awaiting_call`, `call_completed`, `human_follow_up`.

### Email

| Endpoint | Role | Purpose |
| --- | --- | --- |
| `GET /api/emails` | Viewer | Inbox. Parameters: `filter` (`all`, `unread`, `leads`, `ignored`), `q`, `limit` |
| `GET /api/emails/{id}` | Viewer | Full message. Marks it as read in Pickup, not in Gmail |
| `POST /api/emails/{id}/process` | Agent | Treat a stored, ignored or failed message as an enquiry |
| `POST /api/emails/sync` | Agent | Check Gmail now |
| `POST /api/emails/demo` | Agent | Add a sample email. Demo workspace only |

### Workflow and events

| Endpoint | Role | Purpose |
| --- | --- | --- |
| `GET /api/runs`, `/api/runs/{id}` | Viewer | Workflows, with steps and events |
| `POST /api/runs/{id}/{action}` | Agent | `pause`, `resume`, `cancel`, `approve` or `retry` |
| `GET /api/events` | Viewer | Event log. Parameters: `limit`, `before` |
| `GET /api/events/ticket` | Viewer | One-minute ticket for the live stream |
| `WS /api/events/ws?ticket=...&after=...` | Ticket | Events after that id, then live |

Stream messages are `{"kind": "hello"}`, `{"kind": "ping"}` and `{"kind": "event", "event": {...}}`. To resume, reconnect with a new ticket and the last event id you saw.

### Calls and people

| Endpoint | Role | Purpose |
| --- | --- | --- |
| `GET /api/calls`, `/api/calls/{id}` | Viewer | Calls. The detail has the timeline and transcript |
| `GET /api/calls/{id}/recording` | Agent | Audio, if Sarvam has it and recordings are enabled |
| `GET /api/handovers` | Viewer | `status=active` or `resolved` |
| `PATCH /api/handovers/{id}` | Agent | `accept`, `assign`, `resolve` or `reopen` |
| `GET /api/follow-ups` | Viewer | `status=open`, `done` or `cancelled` |
| `PATCH /api/follow-ups/{id}` | Agent | Change status, date or assignee |

### Integrations

| Endpoint | Role | Purpose |
| --- | --- | --- |
| `GET /api/integrations` | Viewer | Status of each one. Secrets are never returned |
| `PUT /api/integrations/ai/{kind}` | Admin | Check and save a key. `kind` is `gemini` or `groq` |
| `POST /api/integrations/ai/{kind}/test` | Admin | Check the key in use |
| `PUT /api/integrations/sarvam` | Admin | Save details. This switches calling off |
| `POST /api/integrations/sarvam/test` | Admin | Check the credentials. Places no call |
| `POST /api/integrations/sarvam/toggle` | Admin | Switch calling on or off. Needs a successful test |
| `POST /api/integrations/gmail/connect` | Admin | Returns Google's sign-in address |
| `GET /api/integrations/gmail/mailboxes` | Admin | Labels to choose from |
| `PUT /api/integrations/gmail/mailbox` | Admin | Choose the label to watch |
| `DELETE /api/integrations/{kind}` | Admin | Disconnect `gmail`, `gemini`, `groq` or `sarvam` |
| `POST /api/integrations/website/keys` | Admin | Create a form key. Shown once |
| `DELETE /api/integrations/website/keys/{id}` | Admin | Revoke a form key |

### Webhooks and health

| Endpoint | Authentication | Purpose |
| --- | --- | --- |
| `POST /api/webhooks/voice/{provider}/{call_id}/{signature}` | HMAC in the address | Call result |
| `POST /api/webhooks/gmail` | Google-signed token | New mail |
| `GET /healthz` | None | The process is alive |
| `GET /readyz` | None | The database answers. Also reports the worker and queue |
