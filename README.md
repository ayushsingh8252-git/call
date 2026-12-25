# Pickup

Pickup answers business enquiries before they go cold. It takes enquiries from a website form and a Gmail inbox, uses Gemini or Groq to extract and qualify each lead, calls customers who agreed to a call through Sarvam, and hands interested people to your team. Every step appears live in the browser as the backend commits it.

- [ARCHITECTURE.md](ARCHITECTURE.md): how it works, the database, and the safety rules
- [API_DOCUMENTATION.md](API_DOCUMENTATION.md): endpoints, the public form API, webhooks
- [DEPLOYMENT.md](DEPLOYMENT.md): production setup, provider setup, backups

## Run it locally

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js 22.

**1. Configure.** Copy `.env.example` to `.env`, then fill in the two required secrets:

```sh
python -c "import secrets;print(secrets.token_urlsafe(48))"                              # JWT_SECRET
python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"   # ENCRYPTION_KEY
```

**2. Start the database, API and worker.**

```sh
docker compose up -d --wait postgres
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --port 8000 --timeout-keep-alive 75
```

In a second terminal, from `backend`:

```sh
uv run python -m app.workers.tasks
```

**3. Start the web app.** In a third terminal, from `frontend`:

```sh
npm install
npm run dev
```

Open http://localhost:3000. The home page shows what Pickup does and lets you try the AI on a message. **Open the app** goes straight to your workspace. You also get a separate demo workspace, **UrbanNest Properties**. Switch to it at the top left.

**There is no sign-in.** Anyone who can open the app can see and change every lead. The commands above listen on this computer only. Read [DEPLOYMENT.md](DEPLOYMENT.md) before putting it on a server.

To run everything in containers instead: `docker compose --profile app up --build`.

### If port 3000 or 8000 is taken

Check that the page says **Pickup**. If another project holds port 3000, `npm run dev` moves to 3001 without stopping, and changes fail there because the configured addresses still say 3000. Choose your own ports instead.

With containers, set `WEB_PORT` and `API_PORT` in `.env`. The addresses follow:

```sh
WEB_PORT=3200
API_PORT=8200
```

From source, change four addresses in `.env` (`APP_URL`, `FRONTEND_URL`, `BACKEND_URL`, `GOOGLE_REDIRECT_URI`), start the API with `--port 8200`, and tell the web app where the API is:

```powershell
$env:API_ORIGIN = "http://127.0.0.1:8200"; $env:PUBLIC_BACKEND_URL = "http://localhost:8200"; npm run dev -- -p 3200
```

On Windows, use `127.0.0.1` rather than `localhost` in `DATABASE_URL`. `localhost` tries IPv6 first and adds about two seconds to every new connection.

### If a Docker build hangs while downloading

On some Windows machines, downloads stall inside Docker but work outside it. Build through Docker Desktop's own proxy:

```sh
docker compose --profile app build --build-arg HTTPS_PROXY=http://http.docker.internal:3128 --build-arg HTTP_PROXY=http://http.docker.internal:3128
```

## Try the demo

The demo needs a Gemini or Groq API key, because the analysis is real. Set `GEMINI_API_KEY` or `GROQ_API_KEY` in `.env`, or save a key under **Integrations**. Without one, the workflow stops and says so.

1. Switch to the demo workspace at the top left.
2. Open **Lead workspace**. Choose **Fill demo details** and submit, or add a demo email under the inbox.
3. Watch the workflow run to the voice step, which waits for Sarvam.

Demo leads are labelled, kept in their own workspace, and never called, even when Sarvam is configured.

## What needs credentials

| Provider | Needed for | Without it |
| --- | --- | --- |
| Gemini or Groq | Extraction, qualification, call analysis | Enquiries are saved and wait. They resume when a key is added. With both keys, one takes over when the other fails |
| Google OAuth client | Reading a Gmail inbox | The website form and demo emails still work |
| Gmail Pub/Sub | Instant new-mail notifications | Mail is checked every 60 seconds |
| Sarvam | Voice calls | Leads are qualified, then wait at the voice step |

[DEPLOYMENT.md](DEPLOYMENT.md) has the setup steps for each one.

## Tests

```sh
docker compose --profile test up -d --wait postgres-test

cd backend && uv run pytest && uv run ruff check .

cd frontend
npm run typecheck
npm test
npx playwright install chromium     # once
npm run build && npm run e2e
```

- **Backend tests** use a real PostgreSQL database. Gemini, Groq, Sarvam and Gmail are played by local stand-ins that speak the vendors' documented formats, so the real adapters run.
- **End-to-end tests** drive a real browser against the production web build, the API, the worker and PostgreSQL. Only the AI and Sarvam are stand-ins.
- To use an installed browser instead of downloading one, set `PW_CHANNEL=chrome` or `PW_CHANNEL=msedge`. Set `PW_WORKERS=3` to go faster on a machine with memory to spare.

Tests never read `.env`, never contact a vendor and never place a call.

## Layout

```text
backend/app/api          HTTP routes
backend/app/services     intake, intelligence, orchestration, email, voice, handover
backend/app/providers    Gemini, Groq, Gmail and Sarvam adapters
backend/app/events       event log and WebSocket stream
backend/app/workers      background worker
backend/devtools         stand-in vendors for tests; never imported by the app
backend/migrations       database migrations
frontend/src             Next.js app
frontend/tests, e2e      component and browser tests
```
