# Design decisions

Short records of the main choices in Stock Insights: what was decided, why, and what it costs.

## 1. Facts come from code; the model only explains them

**Decision.** Prices, moving averages, risk figures, trends and peer comparisons are computed in Python (pandas, yfinance). Claude receives them as a `<data>` block and is told to make factual claims only from it.

**Why.** A language model can state a wrong number fluently. Numbers a user may act on should be reproducible and testable.

**Trade-off.** The assistant can't answer questions the data doesn't cover (for example a company's CEO). It says so instead, which the evaluation checks.

## 2. The model proposes watchlist changes; the person confirms

**Decision.** When asked to change a watchlist, Claude returns proposed actions. The server checks each one against the person's real watchlists (names, tickers, limits), and nothing changes until the person clicks Confirm, which uses the same endpoints as the rest of the app.

**Why.** A misread request, or text planted in a news headline, should never be able to change someone's data on its own.

**Trade-off.** One extra click per change.

## 3. Research candidates are listed by code, and the model never sees them

**Decision.** When the person asks what to research for a watchlist, the app finds peer stocks and appends the list itself. Claude is only told that a list will appear and writes a short summary of the watchlist's gaps.

**Why.** The evaluation showed Claude adding details about candidates from its own knowledge (regions, store formats), even with a prompt rule against it, and later repeating the list in its own words. Removing the candidates from its input removed both problems.

**Trade-off.** Candidate descriptions are plain ("Industry peer of AMZN") rather than rich. Richer descriptions would need a trusted data source, not the model.

## 4. Replies use a tool with a fixed schema, not hand-written JSON

**Decision.** The chat call forces a `reply` tool whose input is `{answer, actions}`. The API returns structured data, and the existing parser and safety checks run on it.

**Why.** With prompt-instructed JSON, answers containing quoted text sometimes produced invalid JSON, and the person saw an error. The evaluation caught this in a multi-turn case.

**Trade-off.** Tied to the API's tool-use feature. A fallback still reads plain text if no tool call comes back.

## 5. A live evaluation, separate from unit tests, graded by code

**Decision.** 26 real questions run against Claude on demand (`python -m evals.run_chat_eval`), using the production prompt, parser and safety checks with fixed sample data. Every check is plain code, not a second model.

**Why.** Unit tests replace the model with canned replies, so they can't show how the model actually behaves. Code-based checks give the same score for the same answer, so a change in score means the prompt or model changed.

**Trade-off.** Pattern checks can be wrong. Two failures turned out to be the checks, not the model, so every failure is read before the prompt is changed. The evaluation costs a few cents per run and needs a key, so it isn't part of CI.

## 6. AI cost has hard daily limits

**Decision.** Each user and the whole app have daily AI limits. A request reserves its slot atomically in the database before calling the API and is refunded if the call fails. Users can also send their own Anthropic key per request; it is never stored.

**Why.** A public demo on the server's key must have a predictable worst-case bill.

**Trade-off.** If many people use the demo, AI features pause until the next day.

## 7. Watchlists use optimistic locking

**Decision.** Each watchlist has a version number. An update must name the version it was based on; if someone else changed the list first, the server returns 409 and the page shows a conflict notice instead of overwriting.

**Why.** Two open tabs, or the chat and the page, could otherwise overwrite each other's changes without anyone noticing.

**Trade-off.** Occasionally a person has to redo a change after a conflict.

## 8. Postgres in production, SQLite on a laptop

**Decision.** `DATABASE_URL` points to Postgres (Neon or Railway) when deployed. Without it, the app uses a local SQLite file, and on Railway it refuses to start without Postgres.

**Why.** Anyone can run the app locally with no setup, while production keeps a real database.

**Trade-off.** The two databases differ in places, so the tests can also run against Postgres (`TEST_DB_BACKEND=postgresql`).

## 9. Security checks warn before they block

**Decision.** Every pull request runs pip-audit, npm audit and gitleaks (full history), and Dependabot opens weekly grouped update PRs. The security job is warn-only for now (`continue-on-error: true`).

**Why.** A new vulnerability can be published against an unchanged dependency at any time. Starting in warn mode shows what the checks find without a surprise red build; all three were clean when added, so switching to blocking is one line.

**Trade-off.** While warn-only, a finding can be merged unnoticed unless someone reads the job. The live chat evaluation stays out of CI because it calls a paid API (see 5).
