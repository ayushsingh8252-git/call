# Deployment

These steps put Pickup on one Linux server with Docker. Caddy obtains and renews the HTTPS certificate.

## 1. Prepare the server

- Install Docker with the Compose plugin. Allow at least 2 GB of memory, because the web app is built on the server.
- Point a DNS record, such as `pickup.example.com`, at the server.
- Open ports 80 and 443.

## 2. Configure

```sh
git clone <your repository> pickup && cd pickup
cp .env.production.example .env.production
chmod 600 .env.production
```

Fill in `DOMAIN`, `POSTGRES_PASSWORD`, `JWT_SECRET` and `ENCRYPTION_KEY`. The file shows a command for each. The app refuses to start if a required value is missing or malformed.

Keep a copy of `ENCRYPTION_KEY` somewhere safe. Saved provider credentials cannot be read without it.

## 3. Limit who can open it

Pickup has no sign-in. **Anyone who can reach the server can read every customer's details, change settings and start calls.** Choose one of these before you start:

- Keep the server on a private network or VPN, and open ports 80 and 443 only to that network.
- Put a login in front of it, such as Cloudflare Access, or Caddy's [basic_auth](https://caddyserver.com/docs/caddyfile/directives/basic_auth).

Leave `/api/public/*` and `/api/webhooks/*` reachable, or your website form and call results stop working. They check their own keys and signatures.

Then set `ALLOW_OPEN_ACCESS=true` in `.env.production`. Until you do, the app refuses to start.

## 4. Start

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.production ps
```

Migrations run first. The API starts only if they succeed.

Check that `worker` is `true`:

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production exec api \
  python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/readyz').read().decode())"
```

Open `https://<your domain>`. Add the people you assign leads to under **Settings**.

## 5. Connect the providers

### AI: Gemini, Groq or both

Create a key in Google AI Studio or the [Groq console](https://console.groq.com/keys), and save it under **Integrations** or in `.env.production`. With both, `LLM_PROVIDER` is asked first and the other takes over when it fails. Free tiers have small daily limits.

For Gemini, use a paid key for real customers, and check Google's data terms for the tier you choose. The model is `GEMINI_MODEL`, by default `gemini-helium`. If you change it, update the two price settings, which are used for cost tracking.

### Gmail

1. In Google Cloud, create a project and enable the **Gmail API**.
2. Configure the OAuth consent screen with the scope `https://www.googleapis.com/auth/gmail.readonly`.
3. Create an OAuth client of type **Web application**. Add this redirect address: `https://<your domain>/api/integrations/gmail/callback`
4. Put the client id and secret in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and run the `up` command again.
5. Choose **Integrations > Connect Gmail**.

This scope is restricted. While the consent screen is in testing, only listed test users can connect, and Google expires their access after seven days. An app for people outside your own Google Workspace needs Google's verification, so start that early. An **Internal** app used within one Google Workspace does not.

**Instant notifications (optional).** Without them, mail is checked every 60 seconds.

1. Create a Pub/Sub topic. Give `gmail-api-push@system.gserviceaccount.com` the **Pub/Sub Publisher** role on it.
2. Create a service account for the push subscription.
3. Create a **push** subscription to `https://<your domain>/api/webhooks/gmail`. Enable authentication, and choose that service account and an audience.
4. Set `GMAIL_PUBSUB_TOPIC` (`projects/<project>/topics/<topic>`), `GMAIL_PUSH_AUDIENCE` and `GMAIL_PUSH_SERVICE_ACCOUNT`, then run the `up` command again.

### Sarvam

1. In Sarvam, create a voice agent, publish a version, and connect a phone number.
2. Declare these agent variables, and use them in the agent's instructions: `customer_name`, `business_name`, `enquiry_summary`, `call_brief`, `approved_information`.
3. In the agent's instructions, tell it to answer only from `approved_information`, to offer a person when asked, and to end the call when the customer wants to stop.
4. Enter the details under **Integrations > Sarvam voice**, choose **Save**, then **Test connection**, then **Turn calling on**.
5. Make the first call to your own number. Submit an enquiry with it, with the consent box ticked.

The adapter follows Sarvam's published API reference, but it has not been run against a live Sarvam account. Treat step 5 as the acceptance test.

Set Sarvam up in the app rather than with the `SARVAM_*` variables. Only details saved in the app can be tested and switched on and off there.

### Before you call customers in India

The app enforces recorded consent, opt-outs, calling hours and AI disclosure. It cannot settle the legal side. Confirm with your telephony provider and an adviser that your number series, registration and consent wording meet TRAI's commercial-communication rules and data-protection law. The app does not query the Do Not Disturb registry. It acts on a rejection reported by Sarvam.

## Update

```sh
git pull
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
```

Take a backup first. Workflows that are running continue after the restart.

## Backups

The `backup` service writes a dump to `./backups` every day. It never deletes one, so decide how long to keep them, and copy them to another machine.

Restore into the running database:

```sh
C="docker compose -f docker-compose.prod.yml --env-file .env.production"
$C stop api worker
$C exec -T postgres pg_restore -U pickup -d pickup --clean --if-exists < backups/<file>.dump
$C up -d
```

This replaces the current data. Practise on a spare server before you need it.

## Monitoring

- `/healthz` is the liveness check and `/readyz` is the readiness check. Neither is reachable from the internet.
- Alert when `/readyz` reports `"worker": false` or a growing `jobs.failed`.
- Logs are JSON, one object per line, with secrets, email addresses and phone numbers redacted. Alert on `"level": "ERROR"`. No external error tracker is included.

## Growing

- Run more workers with `--scale worker=3`. Locks keep each workflow on one worker.
- With more than one API process, set `REDIS_URL` so rate limits are shared.
- To use a managed database, change `DATABASE_URL` in the compose file and remove the `postgres` and `backup` services.

If you replace Caddy, your proxy must support WebSockets, pass `/api/*` to the API and everything else to the web app, and set `X-Forwarded-For` itself instead of trusting the visitor's.
