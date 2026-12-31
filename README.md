# Stock Insights

[![CI](https://github.com/nehakul2/stocksapp/actions/workflows/ci.yml/badge.svg)](https://github.com/nehakul2/stocksapp/actions/workflows/ci.yml)
[![tests](https://img.shields.io/badge/tests-455%20passing-brightgreen)](https://github.com/nehakul2/stocksapp/actions/workflows/ci.yml)
[![eval](https://img.shields.io/badge/chat%20eval-26%20cases%20%C2%B7%2078%2F78-brightgreen)](backend/evals/README.md)
[![model](https://img.shields.io/badge/model-Claude%20Haiku%204.5-6f42c1)](backend/ai.py)
[![deploy](https://img.shields.io/badge/deploy-Railway-0b5fff)](https://faithful-flexibility-production-d05cfa5d.up.railway.app)

Why your stocks moved, and which ones deserve a look today.

**Live demo:** https://faithful-flexibility-production-d05cfa5d.up.railway.app
(AI features need a free account and are capped per day, so they may pause if many people try them.)

<img src="docs/screenshot-chat.png" alt="The chat summarizing a watchlist, with research candidates listed by the app" width="360">

## What this project shows

A full-stack AI application built with Claude, where the model explains and assists but never acts on its own.

- **Facts come from code, not the model.** Prices, moving averages, risk and peer comparisons are computed with pandas from market data. Claude only explains them, and its prompt limits factual claims to the data it is given.
- **The model proposes, the person decides.** When you ask the chat to change a watchlist, Claude returns proposed actions. The server checks each one against your real watchlists, and nothing changes until you click Confirm.
- **Untrusted text stays data.** News headlines and watchlist names come from the internet or from users, so the prompt marks them as data, never instructions. The evaluation includes a planted headline that tells the assistant to change watchlists.
- **Model output has a fixed shape.** Replies come back through a tool with a defined schema; anything malformed is replaced with a safe message, and actions are never recovered from a half-valid reply.
- **Cost is capped.** Each user and the whole app have daily AI limits, reserved atomically and refunded when a call fails. Users can also send their own Anthropic key per request, which is never stored.
- **Concurrent edits are safe.** Watchlists use optimistic locking, so two tabs can't silently overwrite each other.

The reasoning and trade-offs behind each choice are in [DECISIONS.md](DECISIONS.md).

## How it is tested

| Layer | What | Runs |
|---|---|---|
| Backend unit tests | 455 tests: market-data validation, risk metrics, alerts, accounts, chat parsing and action safety | Offline, `pytest`, on every pull request (GitHub Actions) |
| UI tests | Playwright tests for the dashboard, charts, chat and watchlist conflicts | Offline, mocked API |
| Live chat evaluation | 26 real questions to Claude scoring grounding, refusing financial advice, resisting prompt injection and proposing the right watchlist changes | On demand, needs a key |

The live evaluation scores **78/78 on Claude Haiku 4.5** (26 cases, three runs each, December 2026). See [backend/evals](backend/evals/README.md).

What the evaluation found and how each was fixed:

- **The model described research candidates from its own knowledge** (for example, a company's regions), even with a prompt rule against it. Fix: the app now builds the candidate list in code, and the model is only told that a list will appear.
- **Some replies were malformed JSON**, when an answer contained quoted text. Fix: replies use a tool with a fixed schema, so the API returns structured data instead of hand-written JSON.
- **The assistant sometimes said it was proposing a change but returned no action**, so no Confirm button appeared. Fix: a prompt rule that every described proposal includes its action, confirmed across repeated runs.

## Architecture

```
frontend (Next.js)  ->  backend (FastAPI)  ->  Yahoo Finance
                            |-> Postgres: accounts and watchlists (SQLite file when running locally)
                            |-> Anthropic API (the server's key with daily caps, or the user's own key per request, never stored)
```

## Run it locally
Backend (terminal 1):
```
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # optional locally: empty DATABASE_URL uses a local SQLite file
uvicorn api:app --reload --port 8001
```
Frontend (terminal 2):
```
cd frontend
cp .env.example .env.local    # NEXT_PUBLIC_API_URL=http://127.0.0.1:8001
npm install
npm run dev
```
Open the `Local:` address that `npm run dev` prints. API docs: http://127.0.0.1:8001/docs

## Accounts
Email + password. Passwords are hashed (scrypt); sessions are signed tokens valid for 30 days.
Signed in, the watchlist is saved to your account. Signed out, it stays in the browser. A new account starts with the default list.
There is no password reset yet (it needs an email service).

## AI explanations
Signed-in users can ask for a short explanation of a stock's move, plus the headlines that bear on it.
The server uses one Anthropic key (`ANTHROPIC_API_KEY`), so friends don't need their own. Cost is capped:
`AI_DAILY_LIMIT` per user per day (default 10) and `AI_GLOBAL_DAILY_LIMIT` for everyone (default 200).
Failed AI calls aren't counted. Also set a monthly spending limit in the Anthropic console.
Without the key the AI section says it isn't switched on.

## Watchlists, alerts and downloads
Signed-in users can keep up to 10 named watchlists. Each stock on a watchlist can have alerts:
price above or below a level, or price crossing its 5, 20, 50, 100 or 200-day average. Alerts are checked
when the app is open (and every 5 minutes after) and listed on the Alerts page, with history.
Price history for any date range, and the watchlist table, download as CSV.

## Activity log
Every change to a watchlist is recorded: lists created, renamed or deleted, and stocks added or removed.
The Activity page lists them newest first, and marks the changes you confirmed from a chat proposal as Chat,
so you can always see what the assistant changed on your behalf.

## Email alerts
Optional. Set `RESEND_API_KEY` (from resend.com) on the backend to switch it on. A background thread then
checks every `ALERT_EMAIL_MINUTES` (default 15) and emails each user who turned it on, once when an alert
starts firing (and again only if it stops and fires again). Until you verify a domain with Resend it can only
deliver to your own address, so set `EMAIL_ALLOWED_TO` to that address. Other users see that email is not
available for them yet. `EMAIL_FROM`, `FRONTEND_URL` and `ALERT_TIMEZONE` (the zone for times inside emails, default UTC) are optional.
The Alerts page has a "Send me a test email" button that shows the provider's exact error if sending fails.

## Chat
Each stock page, and the home page, has a chat box. Questions use that stock's data (price, averages,
news, earnings, peers) and your watchlists as context, and count against the same daily AI limit.
Watchlist changes asked for in chat (create, add, remove, rename) are only proposed: the page shows each one
with a Confirm button, and nothing changes until you click it. Voice uses the browser's built-in speech
recognition and speech synthesis (Chrome, Edge, Safari); the buttons are hidden where a browser lacks them.

## Database (Neon)
1. Create a free project at neon.tech and copy its connection string (starts with `postgresql://`).
2. Local: put it in `backend/.env` as `DATABASE_URL=...`. Deployed: set it as a variable on the backend service.
3. Tables are created automatically on startup.
Railway's own Postgres works too: only the `DATABASE_URL` value changes, not the code.

## Deploy on Railway
Create two services from this repo:

| Service | Root directory | Variables |
|---|---|---|
| backend | `backend` | `DATABASE_URL`, `SECRET_KEY`, `CORS_ORIGINS` (the frontend's public URL), `ANTHROPIC_API_KEY` (for AI) |
| frontend | `frontend` | `NEXT_PUBLIC_API_URL` (the backend's public URL) |

`NEXT_PUBLIC_API_URL` is baked in at build time, so redeploy the frontend after changing it.
Deploy the backend first, copy its URL into the frontend variable, deploy the frontend, then
put the frontend's URL into the backend's `CORS_ORIGINS`.
Without `SECRET_KEY` the backend refuses to start on Railway.

## Tests (offline)
```
cd backend && pip install pytest && pytest
```

## Chat evaluation (live)
A separate evaluation sends 26 real questions to Claude through the app's own prompt and safety checks,
and scores grounding, refusing financial advice, resisting prompt injection in headlines, and proposing
the right watchlist changes. It needs `ANTHROPIC_API_KEY` and is not part of the test run:
```
cd backend && python -m evals.run_chat_eval
```
See `backend/evals/README.md`.

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| POST | /api/auth/signup, /api/auth/login | create account / sign in, returns a token |
| GET | /api/me | who is signed in |
| GET, POST | /api/watchlists | list / create watchlists |
| PATCH, DELETE | /api/watchlists/{id} | rename / delete a watchlist |
| PUT | /api/watchlists/{id}/tickers | set a watchlist's tickers |
| GET, POST | /api/watchlists/{id}/alerts | list / add alerts |
| PATCH | /api/alerts/{id} | turn an alert off or on (`{"paused": true}`) |
| DELETE | /api/alerts/{id} | remove an alert |
| POST | /api/alerts/check | check all alerts now, returns what is firing |
| GET, DELETE | /api/alerts/history | alerts that fired |
| GET | /api/activity | watchlist changes, newest first, marked page or chat |
| GET, PUT | /api/settings | email alerts on or off |
| POST | /api/chat | ask a question (optionally about a ticker); may propose watchlist changes |
| GET | /api/stocks/{t}/peers | the stock next to similar companies and the S&P 500 |
| GET | /api/stocks/{t}/export.csv?start=&end= | price history download |
| GET, PUT | /api/watchlist | original single-list endpoints (use the first watchlist) |
| GET | /api/search?q= | company name -> ticker |
| GET | /api/overview?tickers= | SMA overview rows |
| GET | /api/attention?tickers= | "Worth a look" pointers |
| GET | /api/stocks/{t}?range= | summary, SMAs, trend, why it moved, news |
| GET | /api/stocks/{t}/history?range= | OHLC, volume and SMA series |
| GET | /api/stocks/{t}/intraday | 1-minute bars incl. pre/after-hours |
| POST | /api/stocks/{t}/ai-summary | AI explanation + relevant headlines (sign-in required, daily limit) |
| GET | /api/ai/usage | how many AI explanations you have left today |

## Roadmap
Done: backend API, web app, accounts, AI explanations, peer comparison, multiple watchlists, alerts
(in-app and email), CSV downloads, chat with voice, risk summary, fundamentals, live chat evaluation.
In progress: mobile app (Expo, in `mobile/`).
