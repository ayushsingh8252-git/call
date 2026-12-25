# Architecture

## Overview

```text
 Website form ─┐                                        ┌─ Gemini / Groq (extract, qualify, analyse calls)
 Your website ─┼─> API (FastAPI) ─> PostgreSQL <─ Worker ┼─ Gmail    (read-only)
 Gmail push ───┘        │              │                 └─ Sarvam   (calls)
                        │      NOTIFY  │                        │
 Browser <── WebSocket ─┴──────────────┘ <───── webhook ────────┘
```

There are three processes: the web app (Next.js), the API and the worker. The API and the worker share one codebase and one PostgreSQL database.

**PostgreSQL is also the queue.** A job is written in the same transaction as the state it acts on, so a saved enquiry can never miss its workflow and a rolled-back one can never start it. That is why there is no Celery. Redis is optional and only shares rate limits between several API processes.

## Workflow

`services/orchestration/engine.py` is a persistent state machine. Each handler does one state's work, then commits the next state and its events together. Network calls happen between transactions. If the worker dies, another picks the job up from the last committed state.

```text
RECEIVED > VALIDATING > EXTRACTING > ANALYSING > QUALIFIED
  > CHECKING_CALL_ELIGIBILITY
      not eligible ........ HUMAN_REVIEW
      no provider ......... WAITING_FOR_CONFIGURATION   resumes when Sarvam is switched on
      needs a yes ......... WAITING_FOR_APPROVAL
      outside hours ....... waits, resumes by itself
  > CALL_QUEUED > CALL_INITIATING > CALL_IN_PROGRESS > CALL_COMPLETED > OUTCOME_ANALYSIS
  > HUMAN_HANDOVER | FOLLOW_UP_REQUIRED | CLOSED
```

The four logical agents are modules, not services:

| Agent | Module | Job |
| --- | --- | --- |
| Lead intake | `services/lead_intake`, `services/email` | Normalise, deduplicate, create or update the lead |
| Lead intelligence | `services/lead_intelligence` | Extract, classify, summarise, write the call brief |
| Voice | `services/voice`, `providers/voice` | Eligibility, the call, its result |
| Human handover | `services/human_handover` | Package the context, set a deadline, assign |

## Live events

Activity reaches the screen one way: a row in `agent_events`, committed with the work it describes.

1. `publish()` takes a short lock per workspace, so event ids are in commit order.
2. PostgreSQL `NOTIFY` wakes the WebSocket connections when the transaction commits.
3. Each connection reads its own rows after the last id it sent.

Reconnects, missed notifications and several API processes all use that same replay. The browser reconnects with its last id, so it misses nothing. The frontend has no timers that pretend to be progress.

## The model's opinion is checked

- Output must match a Pydantic schema. The prompt version, model, tokens and cost are stored with each result.
- With two AI keys, `LLM_PROVIDER` is asked first. On any failure the other is asked, for up to three rounds. A provider that is out of quota or rejects its key is not asked again for that request.
- Phone numbers and names the source text does not contain are dropped.
- Rules can lower the model's verdict but never raise it. Confidence below 60%, complaints and unreachable leads go to a person. Cold leads are not called.
- Form and email text is sent as data, separate from the instructions, and is marked as untrusted. The model has no tools and cannot trigger anything. Eligibility for a call is decided by code alone.

## Calling rules

Every one of these must pass before a phone rings:

1. The phone number is valid.
2. Consent is on record for that exact number. A number in an email is not consent.
3. The number is not on the opt-out list.
4. The customer was not called in the last 24 hours.
5. Sarvam is configured, tested and switched on.
6. The lead is not a demo lead.
7. The enquiry is recent, or a person approved the call.
8. It is within calling hours. Workspaces can narrow the 9 am to 9 pm window but not widen it.

The opening line is set by the app, not the model, so the assistant always says it is an AI. If recordings are enabled it also says the call may be recorded. An opt-out in any call, or a Do Not Disturb rejection, adds the number to the opt-out list.

**No duplicate calls.** `initiating` is committed before the request leaves. If the connection drops or the worker dies before Sarvam confirms, the outcome is unknown, so the lead goes to a person and is never redialled automatically. The database also refuses a second live call to the same lead.

**What Sarvam does not report.** Sarvam sends one result after a call ends. It sends no ringing or answered events, so the app shows "Waiting for result" and never claims a phone is ringing. If no result arrives, the worker looks it up after 10 minutes and gives up after two hours.

## Database

The schema is in `backend/app/database/models.py` and the migrations are in `backend/migrations`. Every business table carries `workspace_id`.

| Area | Tables |
| --- | --- |
| Identity | `users`, `workspaces`, `workspace_members` |
| Leads | `leads`, `enquiries`, `email_messages`, `lead_analyses`, `consent_records`, `suppressions` |
| Workflow | `agent_runs`, `agent_events`, `jobs`, `heartbeats`, `llm_usage` |
| Voice | `voice_calls`, `call_events`, `call_transcripts` |
| People | `follow_ups`, `human_handovers` |
| Operations | `integrations`, `form_keys`, `audit_logs` |

## Security

**There is no sign-in.** Every request acts as the owner, the first user in the database, so access has to be limited by the network or a proxy. With `APP_ENV=production` the app refuses to start until `ALLOW_OPEN_ACCESS=true` confirms that this was considered.

| Risk | Protection |
| --- | --- |
| Mixing up workspaces | Every query is limited to the chosen workspace. Rows of other workspaces answer 404 |
| Running up the AI bill from the home page | The try-it box is limited to 6 a minute per address and 200 a day in total |
| Cross-site requests | Writes need a custom header and a matching Origin |
| Injected scripts | Per-request CSP nonce. Email HTML is never rendered |
| Leaked credentials | Provider keys are encrypted and never returned. Form keys are stored as hashes. Logs are redacted |
| Forged call results | Each call has its own callback address, signed with HMAC. The call id in the body must match |
| Replayed webhooks | One result per call, enforced by a unique key |
| Forged Gmail notifications | Google's signed token is verified, including audience and sender |
| Duplicate submissions | An `Idempotency-Key` is required. Emails are unique per provider message id |
| Taking over a lead | A new submission can fill blanks but never replaces contact details already on file |
| Form abuse | Rate limits by address and key, an allowed-website list, a hidden trap field |

Instant-call webhooks from Sarvam are not signed by Sarvam, which is why the signature is in the address. The published documentation describes no signing.

## Adding a provider

Implement the class in the matching `base.py` and choose it in `services/provider_config.py`. Microsoft Graph would implement `EmailProvider`. Nothing outside `providers/` knows a vendor's request format.
