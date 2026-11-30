# Decisions

## November 30, 2026: Keep natural cash comparisons local

A separate, whole-request grammar recognizes conversational sufficiency and
difference requests around independently checked cash/outflow declarations.
The existing parser remains responsible for amounts, currency, operand roles
and the common period. Saved-offer confirmation, current authorization and
source revision still bind the deterministic calculation. Unknown conditions
and operations stay local; appending a database lookup cannot send a supplied
private worksheet to an analytical provider. Pure dataset filters still route
normally. We chose bounded deterministic interpretation over a separate model
classifier to avoid inference latency and any additional private-data surface.
Development tests do not replace fresh independent question qualification.

> **Latest session: stopped November 17 UTC.** Read the [complete next-chat handoff](implementation/PERSONAL_COMPUTER_RESUME_20261117.md).
> Production remains on schema 8; the current operator is unfinished. Earlier sections retain their historical scope.

## November 16, 2026: Separate companion context, numerical learning and weight training

Qualify the installed local model on fixed synthetic SQL before adapting it.
Keep reviewed Aqua help/owned context in bounded scoped data contracts, numerical
trend fitting in an explicit approximate tool, and supervised weight-training
data in a separately reviewed export. Model usage alone is not weight training;
test failures never become training examples automatically. No generic agent
framework, company corpus, arbitrary tools or runtime training dependency is
introduced. These offline components preserve the existing application/SQL
authorization and release gates. See `implementation/LEARNING_PROGRESS.md`.

## November 16, 2026: bind AI experiments and qualify retrieval in isolated replay

The evaluator previously omitted the production per-case call/deadline Budget,
could abandon the run on gold/context failures, rounded fast timings to zero,
and labelled semantic and hybrid retrieval alike. It now preserves complete
outcomes, exact measured timings, explicit hybrid selection and hash-only
experiment/result receipts. A strict paired experiment comparison checks
declared identity matches before the existing execution/latency gate.

A separate networkless synthetic replay uses the retained disposable Bank and
Pagila fixtures, production retrieval/validation/execution and frozen proposed
SQL. This allows meaningful regression work while the live analytical endpoint
returns authoritative NXDOMAIN. It avoids routing fixture evaluation through
production credentials or spending provider quota. Frozen inputs deliberately
do not measure real model or semantic embedding quality; those require a
separate held-out experiment. No production runtime or flag was changed.

See `docs/implementation/AI_QUALIFICATION.md` for the contracts and limits.

Each entry records the decision, the alternatives considered, and why.

## November 16, 2026: Closed routes and restricted discovery

Serve the SPA shell only for the exact current frontend route set, keeping
query-string behavior. Unknown routes and missing files return HTTP404. For
the current restricted rollout, return a plain robots Disallow policy, noindex
HTML metadata and a plain HTTP404 sitemap response. Preserve the existing API,
identity, export, stream, rate and asset configuration bytes. A public discovery
policy needs its own review before expansion; crawler hints do not grant or
restrict application access. CSP/HSTS await actual ingress/browser qualification.

The public inspection tool defaults to a plan. Explicit execution permits only
bounded unauthenticated GETs to fixed Aqua paths, with a credential-free child
and sanitized create-only receipts. Completion of that diagnostic does not
certify launch readiness or authorize a cutover.

## November 13, 2026: Bounded join paths and owned follow-up retrieval

**Decision.** Build approved schema adjacency once per retrieval, retain existing
bridges and add bounded deterministic paths between selected relations. Use at
most two already authorized prior questions in the same embedding call, with a
12,000-byte UTF-8 input cap and no SQL/rows/private identifiers in that input.

**Alternatives.** Repeated whole-catalog scans, full-schema fallback for every
follow-up, a second model planning call, or an external agent/tool framework.

**Reasoning.** Missing join metadata and context-free follow-up embeddings are
concrete retrieval failures. Request-local graph work addresses them within the
existing SQL-only pipeline and its budget, without new providers, storage or
application-data permissions. Component measurements are recorded in
[P12 progress](implementation/P12_PROGRESS.md); model accuracy and complete
application capacity remain separate verification requirements.

## November 13, 2026: Account-scoped workspace shortcuts

**Decision.** Add an on-demand quick switcher over loaded chat titles and
visit-local recovery entries, with explicit navigation to the existing server
search. Bind chat search display to the criteria of its successful page and
distinguish loading, failed and empty results.

**Alternatives.** Search private message bodies, automatically fetch every
history page, persist a client-side search index, or replace the existing sidebar.

**Reasoning.** GH QA's explicit selection and honest lookup-scope patterns fit
Aqua's bounded, owner-scoped workspace. Local title filtering improves navigation
without extra server load, private persistence, provider calls or a new dependency.
Existing unsaved-preference navigation and modal focus guards remain authoritative.
See [the implementation record](implementation/WORKSPACE_IMPROVEMENTS.md).

## October 2026: Stack and layout

**Decision.** FastAPI backend with the NL2SQL pipeline in `backend/nl2sql/`, React and Vite frontend, Gemini API (AI Studio keys) as the model, PostgreSQL on Tiger Cloud as the database, deployed with docker-compose at `/srv/bank-ai`.

**Alternatives.** Streamlit UI with code in `src/nl2sql/` (the original plan); Ollama as the primary model (the starter code).

**Reasoning.** The repo already had a working FastAPI, React, and docker-compose setup, and the frontend owner is building in React, so Streamlit would have been thrown away. Gemini's free API tier is stronger than models the server can run locally. Ollama stays available for serving the fine-tuned open model later, behind the same `llm.py` interface. The model name is read from env so the team can switch to whichever Gemini or Gemma model performs best without code changes.

## October 2026: Ollama qwen3:8b as the default model, Gemini as backup

**Superseded** by "Gemma 4 through the Gemini API as the default model" below. Kept for the record of why Ollama was chosen first.

**Decision.** Use `qwen3:8b` on Ben's Ollama server (reached over Tailscale) as the default model, with reasoning on. Keep Gemini as an optional backup behind the same `llm.py` interface. This changes the model part of the stack decision above.

**Alternatives.** Gemini (`gemini-3.6-flash`) as the only model; `qwen3:4b` (Ben's original default); `qwen2.5-coder:7b`; `qwen3:8b` with reasoning off.

**Reasoning.** Gemini's free tier turned out to allow only 20 requests per day per project for `gemini-3.6-flash`, and over several days most calls returned 503 (high demand); the SDK's automatic retries also used up quota without returning answers. That is not enough for the Phase 3 evaluation. On Ben's server there is no quota. Run against a SQLite copy of Sakila on 18 test questions, `qwen3:8b` with reasoning on got 18/18; with reasoning off it was about 13x faster but got one revenue query wrong while still running without error, so reasoning stays on by default. `qwen2.5-coder:7b` got 3 of 5 on an earlier set and `qwen3:4b` cannot turn reasoning off. Replies are constrained to `{"sql": ...}` with a JSON schema, which stopped reasoning text from leaking into the SQL.

## October 2026: Audie's Tiger Cloud service is the production database

**Decision.** The team's production database is the Tiger Cloud service in Audie's project (Postgres 18, Pagila v3.1.0, `nl2sql_reader` role). Every `.env`, test and `db/` script points at it.

**Alternatives.** Andrew's separate Tiger Cloud service; keeping both in step.

**Reasoning.** Audie's service already had Pagila and the reader role, and the team was using it. Two databases with different data would give different answers to the same question and break the evaluation. `db/02_load_pagila.sh` is pinned to the same Pagila version (v3.1.0) so a rebuild matches production row for row.

## October 2026: gemini-embedding-2 at 768 dimensions for retrieval

**Decision.** Embed schema descriptions and example questions with `gemini-embedding-2`, requesting 768 dimensions, stored in `vector(768)` columns in a separate `retrieval` schema. (When this was decided, generation stayed on Ollama; it later moved to Gemma 4, see below.)

**Alternatives.** `gemini-embedding-001`; `gemini-embedding-2-preview`; the full default size; an Ollama embedding model on Ben's server.

**Reasoning.** `gemini-embedding-2` is the current stable model and free on the API free tier; the preview could change and invalidate stored vectors. 768 dimensions was confirmed to work, keeps rows and the index small, and stays well within index limits. Embeddings from different models cannot be compared, so changing the model means re-embedding every row; each row stores `embed_model` to catch mixing. Retrieval tables live outside `public` so generated SQL cannot read them, and are written only by a separate `nl2sql_indexer` role, never the app's reader role.

## October 2026: Schema read from the database, not a file

**Decision.** `nl2sql/schema.py` reads tables, columns, keys, enum and domain types from the live database as `nl2sql_reader`, once per process, and produces the prompt text, the validator's table allowlist, and one plain-text description per table for retrieval. The temporary `pagila_schema.sql` is removed.

**Alternatives.** Keep a hand-written schema file; read `information_schema` instead of `pg_catalog`.

**Reasoning.** A file drifts from the database the first time someone changes a table. `pg_catalog` exposes what `information_schema` hides (partitions, enum labels, domains). Payment partitions are left out so the model queries the parent table. Short text columns with at most 20 distinct values list them in the prompt (category and language names), so the model matches real spellings; columns that look personal (email, phone, address, user) never list values. Write-only foreign key clauses (`ON UPDATE CASCADE`) are trimmed to save prompt space.

## October 2026: One retry when the model's SQL is fixable

**Decision.** When the validator rejects SQL for a fixable reason (parse error, a table off the allowlist, a hidden column) or the database refuses it (unknown column, type error), the pipeline asks the model once more with the failed SQL and the error. Writes, dangerous functions, catalog access and statement timeouts are not retried.

**Alternatives.** No retry; up to three retries; retry every failure.

**Reasoning.** Most first-try failures are small mistakes the model fixes when shown the error, and one retry recovers them at the cost of one extra call. Retrying a refused write would only produce a different answer to a question that must be refused, and retrying a timeout would run another slow query. `UnsafeQueryError.fixable` carries the distinction from the validator.

## October 2026: Rule-based summaries

**Decision.** `summarize.py` writes the answer text from the rows with fixed rules (one value, one row, or a count plus the first three labelled rows), not with a model call.

**Alternatives.** Ask the model to summarize the rows.

**Reasoning.** A rule-based summary can never state a number the query did not return, adds no latency (answers with reasoning already take seconds), and is fully testable. The table, chart and SQL sit right below it, so it only needs to lead. A model summary can be revisited once evaluation shows the SQL is reliable.

## October 2026: Hidden staff columns at both layers

**Decision.** `staff.password` and `staff.picture` are refused by the validator (by name, through `SELECT *` on staff, and as a whole-row value) and by the database (`db/05_hide_columns.sql` swaps the reader's table grant on `staff` for column grants). `staff_list` is revoked too.

**Alternatives.** Leave `staff` off the allowlist entirely; rely on the prompt not mentioning the columns.

**Reasoning.** Questions about staff ("who took the most payments") are reasonable, so dropping the table loses real questions. Leaving the columns out of the prompt is not access control. Two independent layers follow the project's safety rule.

## October 2026: Evaluation set and metric

**Decision.** `eval/datasets/pagila_v1.jsonl` holds 75 questions on Pagila v3.1.0: 50 `test` (15 easy, 20 medium, 15 hard) that are graded, and 25 `train` that the retrieval indexer may store as examples. Execution accuracy is reported two ways: exact (same rows, column order ignored, numbers rounded to 2 places) and lenient (the answer contains every gold column, extra columns allowed). Ranked questions also compare row order.

**Alternatives.** Compare SQL text; a public benchmark such as Spider.

**Reasoning.** Many different queries are correct, so comparing results is the standard measure. Lenient scoring counts an answer that adds a helpful total column as correct, which matches what a user would accept; exact is reported alongside so neither hides the other. Gold queries avoid ties at any LIMIT boundary and ambiguous columns (Pagila's `active` and `activebool` disagree), and every one passes the validator. Test questions are never stored as examples, or the eval would measure memory.

## October 2026: google-genai in requirements.txt

**Decision.** `google-genai` goes in `backend/requirements.txt`, so the Docker image can embed questions at query time when `RETRIEVAL=on`. `requirements-ml.txt` stays for the fine-tuning stack.

**Alternatives.** Keep it in `requirements-ml.txt` and install that in the image.

**Reasoning.** Retrieval runs inside the web app, so its client is a runtime dependency. The fine-tuning stack (PyTorch, Unsloth) is large and never needed by the web app.

## October 2026: First evaluation, baseline against retrieval

**Decision.** Turn retrieval on in production (`RETRIEVAL=on`), on the strength of the first comparison below. Re-run both modes whenever the model, prompt or dataset changes.

**Results.** `pagila_v1.jsonl`, 50 test questions, `qwen3:4b` with reasoning on (the model set in the server's `.env`), October 4, 2026, on the production Tiger Cloud service.

| | Baseline (every table, no examples) | Retrieval (nearest tables, 3 examples) |
|---|---|---|
| Execution accuracy, exact | 43/50 (86%) | 45/50 (90%) |
| Execution accuracy, lenient | 48/50 (96%) | 49/50 (98%) |
| Easy / medium, lenient | 15/15, 19/20 | 15/15, 20/20 |
| Hard, lenient | 14/15 | 14/15 |
| Rejected by the validator | 0 | 0 |
| Questions that needed the retry | 3 | 1 |
| Median seconds per question | 26.7 | 20.0 |

One baseline question (t47) was first lost to a DNS failure reaching the database, not to the model. It was rerun alone with `python eval/run_eval.py --ids t47` and passed both ways; the baseline column includes that rerun.

**What failed.** Baseline: t24 returned staff ids instead of names; t40 used a LEFT JOIN that returned films with any unrented copy rather than films never rented. Retrieval: t37 grouped actors by name, so the two different actors named Susan Davis were counted as one. Exact-only misses in both runs (t37 to t46) added a helpful count or total column, which lenient scoring accepts.

**Alternatives.** Keep the full schema; wait for a larger question set before deciding.

**Reasoning.** Retrieval was equal or better on every measure (tied on hard questions, ahead on medium ones and overall) and about 6 seconds faster per question, because the prompt is shorter. The gain is small in absolute terms (1 to 2 questions out of 50), so it is evidence, not proof; a larger or harder question set is the next step for the report. The t37 failure points at a real weakness (grouping by name instead of key), but fixing it by editing the prompt after reading test failures would tune to the test set. Any fix must be checked on questions the model has not been graded on, such as new train or held-out questions.

## October 2026: The website calls the real API; the mock stays behind a switch

**Decision.** `frontend/src/services/aquaClient.js` sends questions to `POST /api/query` and loads the model menu from `GET /api/models` through a new `apiClient.js`. Ben's mock moves to `mockClient.js` and runs only when `VITE_AQUA_USE_MOCK=true`. Every answer shows its SQL in a collapsible panel; a refused query shows the SQL that was not run.

**Alternatives.** Delete the mock; call `fetch` from the components; stream partial answers.

**Reasoning.** Keeping the transport in one module means the components Ben built needed no API-specific changes beyond the SQL panel. The mock is still useful for UI work and for `browser-review.mjs`, so it stays, off by default. The backend answers in one piece, so streaming would add complexity for no visible gain. Rate limits, bad questions, proxy error pages and network failures all become the one error shape the UI already renders, so a slow or failed answer never shows a raw error. Showing the SQL is a core requirement of the project.

## October 2026: Production frontend served by nginx, backend on localhost only

**Decision.** The frontend image builds the site and serves it with nginx on port 5173, the port the domain already pointed at. nginx forwards `/api` to the backend, waits up to 300 seconds, limits each visitor to 10 questions a minute with a burst of 5, caps request bodies at 16 KB, and sets basic security headers. The backend now binds to 127.0.0.1, so the public can reach it only through nginx.

**Alternatives.** Keep `npm run dev` in production; Caddy instead of nginx; publish the backend port directly.

**Reasoning.** The Vite dev server is not built for public traffic and rebuilds in memory on every start. Serving on 5173 means whatever routes aqua-ai.us to the server needs no change; HTTPS stays in front of nginx. Each question costs 20 to 80 seconds of model time, so without a limit one visitor could tie up the free Gemma quota or Ben's machine. With Cloudflare in front, nginx keys the limit on `CF-Connecting-IP`. Binding the backend to localhost closes the path around the rate limit. Commands on the server itself (`curl localhost:8000`, the eval) still work.

## October 2026: Retry Gemini server errors, then fall back to Ollama

**Decision.** Each Gemini call gets three attempts with a short backoff (about 2 then 4 seconds), for HTTP 500, 502, 503 and 504 only. If Gemini still fails with one of those, a 429 (spent quota) or a timeout, and `LLM_FALLBACK` is on (the default), `llm.complete()` sends the same prompt to Ollama. Bad keys and model names (400, 403, 404) never fall back. Every response now carries `model`, the model that actually answered, and the UI shows it as "Answered by". `run_eval.py` turns the fallback off unless `--fallback` is given.

**Alternatives.** Only more retries; only the fallback; switch the default back to Ollama; a paid Gemini key.

**Reasoning.** In the first full Gemma run, 14 of 50 questions (28%) failed on Google's side: 12 HTTP 500 and 2 HTTP 503, even with two quick attempts. The 36 questions Gemma did answer were all correct, so the problem is availability, not quality. More retries help with brief errors; the fallback covers long outages and a spent daily quota, which retries cannot. Retrying a 429 would only spend more quota, so it goes straight to the fallback. Configuration mistakes stay loud so they get fixed instead of silently running on Ollama. Showing the answering model keeps the fallback honest, and keeping it out of the eval by default means the scores still measure the model being evaluated.

## October 2026: Gemma 4 through the Gemini API as the default model

**Decision.** Generate SQL with `gemma-4-31b-it` on the Gemini API free tier (`LLM_PROVIDER=gemini`). Ollama (`qwen3`) on Ben's machine becomes the backup and the automatic fallback. Keep `RETRIEVAL=on`.

**Results.** `pagila_v1.jsonl`, 50 test questions, October 4, 2026, on a local copy of production (Pagila v3.1.0, same roles). Fallback off, so every Gemma number is Gemma alone. Questions lost to Google's HTTP 500 and 503 errors were rerun once with the three-attempt retry; "Outages left" are those that failed again.

| | qwen3:4b baseline | qwen3:4b retrieval | Gemma 4 baseline | Gemma 4 retrieval |
|---|---|---|---|---|
| Exact | 43/50 | 45/50 | 48/50 | 45/50 |
| Lenient | 48/50 | 49/50 | 49/50 | 48/50 |
| Wrong answers (SQL ran, result wrong) | 2 | 1 | 0 | 0 |
| Outages left | 0 | 0 | 1 | 2 |
| Hard questions, lenient | 14/15 | 14/15 | 15/15 | 13/15 (both misses are outages) |
| Median seconds | 26.7 | 20.0 | 40.9 | 47.9 |

In the first full Gemma runs, 14 of 50 questions in each mode failed on Google's side (28%) with the old two-attempt setting. In the reruns with three attempts, 3 of 28 failed again (11%); the runs were at different times, so this is not a controlled comparison.

**Alternatives.** Keep `qwen3:4b` or `qwen3:8b` on Ollama as the default; a Gemini Flash model (about 20 free requests a day); a paid key.

**Reasoning.** Gemma answered every question it reached correctly in both modes, including t37, the duplicate-name trap `qwen3:4b` failed with retrieval, and t24 and t40, which `qwen3:4b` failed without it. It is free and needs no team hardware. Its weaknesses are availability and speed: about 40 to 50 seconds per question, and Google's free tier fails often enough that the retry and Ollama fallback (entry above) are required, not optional.

Retrieval made no measurable difference to Gemma on this set: both modes got every answered question right, so the set is too easy to separate them (a ceiling). Retrieval added more exact-only misses (t38, t41, t46), where Gemma followed the examples in adding a count or total column; lenient scoring accepts those. It stays on because it helped `qwen3:4b`, which is now the fallback, and because it keeps prompts short. Separating the two for Gemma needs the harder question set listed under open items in `CLAUDE.md`.
## October 4, 2026: Google sign-in without an account database

**Decision.** Use Google Identity Services with a JavaScript credential callback. The backend verifies the Google ID token and login nonce, then issues a signed, expiring HttpOnly session cookie. Login and authenticated POST requests require Aqua CSRF tokens and the configured browser origin. Database queries additionally require an explicit account allowlist; empty allowlists deny all queries. Email entries apply only to verified Gmail or Google Workspace identities, while other Google accounts require an explicit Google `sub`. Google sign-in needs no client secret, redirect callback, or account database in this flow.

**Alternatives.** OAuth authorization-code exchange with a client secret; a new accounts database and server-side session store; granting every Google user access to the configured database.

**Reasoning.** Aqua needs identity for sign-in, not access to Google's APIs. The user requested no separate account database and wants Aqua to work over customers' existing databases. Google `sub` provides the stable identity; server configuration supplies access approval for the current single database. A successful login alone must never authorize customer data access. `google-auth[requests]` verifies Google signatures and token claims; `itsdangerous` signs time-limited session and challenge cookies. Signed cookies are readable, so they contain identity and CSRF state only, never customer database credentials or Google tokens. Logout clears the browser session; a copied cookie remains valid until expiry or secret rotation. Multi-customer database routing and durable per-session revocation require a separate design. The frontend implements Google's supported button, session restoration, logout, and authenticated queries, with fictional responses available only in explicit demo mode. Setup and integration are in `docs/google-signin.md`.

## October 4, 2026: Dedicated Aqua sign-in page

**Decision.** Show Google's sign-in controls on `/signin`, reusing Aqua's background, water sparkles, and centered animated logo. Mount the private workspace at `/` only after a live session has query access. Pending-access users stay on the sign-in page with an access recheck and sign-out action. Canonicalize these two paths with the browser History API; direct `/signin` visits need the frontend's `index.html` fallback.

**Alternatives.** Keep the login controls inside the chat screen; introduce a routing dependency for these two views.

**Reasoning.** The user requested a separate sign-in page with Aqua's existing visuals. The auth hook remains mounted across sign-in/workspace transitions, while logout, access failure, and account changes clear private workspace state and abort its queries. This needs no new dependencies or account database. At the user's request, public `/privacy` and `/terms` pages are linked from sign-in, use their supplied AQUA/Benjamin contact details, and describe the current implementation. These pages do not mount authentication, so policy access does not depend on Google or the backend. The owner should review the documents against production practices before publishing.

## October 2026: Gemini Flash-Lite as the default, then Ollama, then Gemma

**Decision.** Generate SQL with `gemini-3.5-flash-lite`. When it is out of quota, down, slow or returns an empty reply, try Ollama (`qwen3` on Ben's machine), then `gemma-4-26b-a4b-it` (`GEMINI_FALLBACK_MODELS`). Supersedes "Gemma 4 through the Gemini API as the default model". Keep the answer size rules on.

**Results.** Pagila v3.1.0 on a local copy of production, October 4, 2026, answer size rules on unless noted, fallback off so each column is one model alone. "Wrong" counts answers whose SQL ran but returned the wrong rows; outages are Google errors that survived the retries.

| | Gemma 4 31B | Gemma 4 26B-A4B | Gemini 3.5 Flash-Lite |
|---|---|---|---|
| `pagila_v1`, lenient | 42/47 (run stopped early) | 50/50 | 48/50 |
| `pagila_v1`, wrong | 0 | 0 | 2 |
| `pagila_v1`, outages | 5 | 0 (paced) | 0 |
| `pagila_size_v1`, lenient | 12/17 (rules off: 9/17, 7 wrong) | 17/17 | 16/17 |
| `pagila_size_v1`, wrong | 0 | 0 | 0 |
| Median seconds | 38.7 | 12.7 | 0.79 |

Flash-Lite's two wrong answers: t29 returned staff ids instead of names, and t50 grouped months as dates rather than month numbers (the totals were right). Its one size miss was an empty reply (a recitation stop), which now moves on to the next model.

**Alternatives.** Gemma 4 26B as the default (most accurate, about 16 times slower); `gemini-3.8-flash` (the newest Flash, about 20 free requests a day); Gemma 4 with its thinking turned to minimal (2 to 3 seconds but 3 of 5 right in a probe).

**Reasoning.** Gemma 4 thinks before answering: 600 to 4,500 hidden reasoning tokens per question, which is the 15 to 90 seconds users waited. Flash-Lite does not, takes the rules as a system instruction and replies in the JSON schema, and answered in under a second with near-Gemma accuracy. Ollama comes second because it has no quota and is the team's own model; any Ollama failure moves on, since Ben's machine may be off. Gemma 26B comes last: free with its own quota and the most accurate, but slow, and its free tier allows 16,000 input tokens a minute (about 8 questions). The answer size rules fixed every plural and tie error the 31B model made without them (7 wrong to 0). `gemini-3.8-flash` can be set as `GEMINI_MODEL` with a paid key; its free tier is too small for a site.

## October 20, 2026: Isolated P00 verification before feature expansion

**Decision.** Use Linux disposable containers for canonical backend verification.
Discard normal service configuration before test collection, disable dotenv,
and select only fixed synthetic bank/Pagila fixture DSNs. Run both datasets and
require every collected test to pass in at least one. Docker removes external
routes; Python socket/libpq tripwires catch mistakes earlier. Preserve the
hosted database connection modules and all business data.

**Alternatives.** Continue testing against a shared service with transaction
rollback; run unit tests alone and skip database permissions; run the network
tripwire natively on Windows. Shared DDL probes are not safe merely because they
usually roll back, and skipped integration checks are not evidence. Windows
asyncio uses loopback for internal coordination; Linux containers avoid weakening
the no-network test policy to accommodate that implementation detail.

**Dependencies and quality.** Hash-lock the observed Linux test runtime, patch
certifi to 2026.10.19 and Vite to 7.3.7 after advisory findings, and validate both
fixtures and frontend build. Production dependency ranges retain the existing
policy plus the certificate security floor; exact deployed lock/image adoption
is still release work. Pin Black/Ruff/pip-audit check-tool versions and GitHub
action commits. Start Ruff with its default correctness rules; Black owns
formatting. Keep test isolation changes separate from AST-equivalent mechanical
formatting. No connection-module or production behavior refactor is hidden in
this baseline cleanup.

**Evidence and next step.** See [P00](implementation/P00.md), its evidence folder
and [the runner guide](../tools/checks/README.md). Human review/commit/push/PR
precedes P01. Tests use synthetic data and mocked providers; they neither enable
public signup nor certify production readiness.

## October 20, 2026: P01 explicit data boundaries and aggregate ingress limits

**Decision.** Recognize one reviewed bank/Pagila table manifest, use static
metadata dictionaries, qualify physical public relations by lexical SQL scope,
allow only reviewed functions and resolve unqualified functions in pg_catalog.
Map errors to fixed diagnostics; authorization/unknown retrieval failures stop.
Key cached successes by exact question plus server-owned identity and revisions.
Bound LRU encoded bytes and entries. Preserve the analytical connection modules
and hosted data. The private application database is P02.

**Evidence.** Synthetic red tests reproduced metadata/error leaks, cache
collisions and namespace/fallback failures. A two-worker proxy admitted all 12
forged-IP requests before the fix. The final matrix passes all 727 distinct
backend tests, 47 frontend tests and the 31-request proxy prevention/recovery
exercise. See [P01](implementation/P01.md) for evidence and limits.

**Tradeoffs.** Static dictionaries require review when datasets change; unknown
functions are refused until reviewed. Exact cache keys reduce hits intentionally.
The socket-peer limiter is aggregate behind the tunnel, so it does not claim
per-account fairness or durable quotas. Trusted original-IP propagation and the
direct API tunnel bypass require a coordinated deployment review. Later phases
add durable account/operation/global admission and capacity testing. No current
live service, account database, hosted DB, public signup or tunnel was changed.

### P01 follow-up: live ingress correction and user architecture clarification

The user requested closure of the direct API tunnel bypass before committing.
Apply only the tested nginx configuration over the current frontend image and
assets, retain its source fix on the server, route both hostnames to loopback
nginx, and verify locally/publicly. The operator authenticated the root-only
tunnel change; no broad sudo permission was installed. Backend and databases
were unchanged. See `implementation/P01_INGRESS.md` for evidence and safe merge
handling of the server's single tracked hotfix.

Adopt the user's browser -> Cloudflare -> gateway -> backend -> separate
application/analytical databases architecture, with backend-owned grants and
private authenticated caches. The user also explicitly requires session creation
to provide no extra capacity. Canonical session ownership, durable revocation,
atomic active-session limits and budgets shared across sessions are mandatory
P03/P07 gates; they are not implemented by P01's stateless cookie or peer quota.
See `security/TARGET_ARCHITECTURE.md` for boundaries and adversarial acceptance.


### P02: separate socket-only application storage and reproducible runtime

Use dedicated PostgreSQL 17 for accounts/session metadata, with a nonlogin owner,
explicit migrator, bounded runtime and SELECT-only backup role. Preserve Tiger
Cloud and its connection modules. P02 only supplies the schema and storage
foundation; authentication cutover and row ownership remain P03.

A production-like disposable rehearsal showed that the proposed internal Docker
bridge did not expose its loopback-published port to the host. Use a Unix socket
volume instead: no DB network or TCP listener, a read-only runtime mount, SCRAM
authentication, and no host firewall or new sudo configuration. Actual installer,
repeated migration, denied DDL, password checks, export and cleanup are exercised
against synthetic resources. Stop rather than adopting a public bind as a fallback.

Use a small checksum-ledger migration module rather than adding an ORM/migration
framework. Serialize migrations using a transaction advisory lock; never migrate
on web startup. Psycopg Pool 3.3.3 supplies bounded connections/waiters and reliable
cleanup; this is the only new runtime dependency. Reset successful and failed
leases with DISCARD ALL, and disable prepared statements for compatible resets.

A P01 release check caught an unpinned SQLGlot upgrade that failed LIMIT ALL
validation. Rebuilding with the already reviewed lock passed the exact-image
suite. P02 makes the pinned Python base/hash-locked graph canonical for production
and CI. Dependency upgrades need explicit lock refresh and regression checks.
Keep readiness internal because it acquires a DB lease. Backups use the restricted
role and preserve ACLs; recovery fences restored sessions/challenges. Synthetic
recovery does not establish production RPO/RTO or complete future auth behavior.

### P03: durable identity, revocation and bounded authentication work

Resolve verified Google issuer/subject to a canonical UUID; never infer account
linking from an email match. Keep only opaque token/challenge digests in storage,
reject legacy signed cookies, and check current account status/epoch/session and
dataset grant on protected operations. Fresh verifier evidence may seed only an
absent explicit legacy approval, with provenance. Revoked grants are tombstones;
re-login cannot silently restore them. Atomic default preferences are empty,
versioned account-owned defaults, not an implemented Settings API.

Commit one-use challenge consumption and peer/global callback admission before
external verification; never hold a database lease while waiting on Google.
Commit canonical-account admission separately from session-cap rejection so
failures/cookie churn cannot reset budgets. Serialize small auth bookkeeping,
bound key cardinality and cleanup, and refuse admission on storage failure. A
covering owner/epoch/idle-expiry index avoids scanning expired history at the
session cap; a 5000-row EXPLAIN/buffer regression verifies the intended range.
These are bounded algorithms, not demonstrated production capacity; P07/P12
remain responsible for AI job ceilings and mixed-load measurements.

The frontend adopts canonical user.id and explicit capabilities while preserving
its facade. Logout clears cookies/state only after durable revocation commits;
failed/logout-pending state stays hidden/inert with retry. Malformed request
validation uses a fixed 422 detail to prevent reflected credentials. Safe auth
events contain only fixed action/reason categories. See implementation/P03.md
for paired red findings/fixes/retests and the explicit maintenance/forward-fix
cutover; never restore unrevocable authentication as a fallback.

### P04: email-first password enrollment and bounded separate mail

Request a mailbox token before choosing a password. Only the verified recipient's
fresh password creates an account/credential, so an unrelated registration click
cannot activate an attacker's pending secret. Keep ASCII email normalization
compatible with existing exact lowercase keys; do not infer alias linking or
add a password to Google-only accounts through recovery. Passwords use consistent
NFC15..128/512bytes, Argon2id19MiB/t2/p1 and a pinned MIT SecLists digest subset,
with integrity/packaging/LF guards. Rehash compatibility is explicit, not arbitrary
encoded cost acceptance. Malformed rows execute real bounded dummy work.

Perform hashing without DB leases after durable peer/address/global admission.
Two durable slots enforce the cap across processes; never assume a paused worker
stopped hashing when a timer expires. Crash recovery is deliberately fail-closed
until all hash-capable workers stop and proven retired slots are cleared. This
spends bounded memory for password security; P12 must still measure mixed load.

Commit reset/epoch/session/link invalidation with an encrypted security notice.
Persist mail as separately keyed AES-GCM ciphertext and use stable idempotency,
bounded leases/retries/expiry in an explicit one-job worker. Reserve recovery and
notice queue/attempt budgets instead of allowing registration to exhaust a FIFO.
Symmetric encryption protects a DB-only leak, not an application/key compromise.
Pausing new registration/recovery leaves existing password login available.
Shared anonymous bootstrap budgets remain an aggregate availability tradeoff.
P05 forms and reviewed real delivery/worker integration must precede activation;
this source does not open signup, start a scheduler or send actual messages.

### P05 browser shell and authentication boundaries — 2026-10-21

Use the approved Opal Figma screens with static exact local assets and semantic
React controls. Remove WebGL from the critical composer/login/home path while
preserving current table/inline-chart rendering. Full history, charts and editable
preferences keep their phase boundaries; the Settings entry is explicitly read-only.

Keep Google and password transports independent. Consume a fresh action-bound
bootstrap before each explicit password POST, with bounded response/deadline and
no automatic credential/email retry. Registration is email-first despite the older
Figma mockup: a mailbox proof precedes password establishment. Keep proof fragments
only in memory and remove them before UI/SDK initialization; navigation uses a
fixed local allowlist rather than return URLs. A route revision, not a bearer in
a React key, resets same-path email journeys.

Separate account identity from dataset entitlement. Preserve hidden/inert drafts
while logout is unresolved and unmount on confirmed missing session or account
switch. Broadcast only session-change metadata across tabs, revalidate on bounded
foreground events and lock cached identity at reset start and in completion
cleanup because a reset can commit even when its response is lost. These client privacy controls supplement
the authoritative server session/grant checks; browser limits never grant capacity.

P04 is deployed with schema 3 after backup, repeat migration and release checks.
The initial P05 baseline passed 117 unit cases, 56 exact-image browser checks, 16 combined real-backend
browser checks and 12 fixture lifecycle regressions. Exact production-flag rebuild
hashes matched that tested frontend image. The later handoff audit reopened the
checkpoint for the follow-up below; those counts do not prove the changed source.
Remote CI and merge remain required. None of these UI changes enables password/email
flags or schedules a worker. Preserve the schema-3 backend during frontend rollback.

### P05 reversible presentation and navigation follow-up — 2026-10-21

The handoff requires a UI rollback flag that preserves current secure auth and
password-only access. Reusing the older P04 image does not satisfy that contract
after password activation. Use `VITE_AQUA_UI_SHELL=opal|legacy` at build time,
forwarded through Docker/Compose `AQUA_UI_SHELL`, default Opal. Reject typos.
Legacy applies the classic blue/glass layout to shared semantic Workspace,
composer, native mobile dialog, account owner and authentication/routes; it does
not restore old auth/WebGL implementations. A runtime URL/storage/theme switch
was rejected because this is an operator deployment rollback, not P09 preferences.

Retain the existing account owner during legal SPA navigation, including pending
or failed logout, so the hidden/inert draft survives Back. Direct public legal
visits still avoid auth bootstrap. Fix policy text to reflect implemented account,
password/email/model processing; do not imply operator/legal approval. Restore
the required search affordance as bounded visit-local title filtering only:
100 conversations, 512 title characters and 120 query characters, no message-body
search or network work. Durable owner-scoped history/search stays P06.

Both variants passed final build, 77 synthetic UI/security and 20 actual
private-backend auth/natural rate-limit recovery checks, with confirmed resource
cleanup. The follow-up also passed 120 unit and 12 fixture-cleanup cases,
Black/Ruff/source/lock/protected-file checks, tablet/intermediate/keyboard-height
and 200% workspace checks. Actual bundle/lazy-load/local timing observations are
recorded, including the classic logo's delivery cost. Final contrast review fixed
legacy search text over the gradient, and both complete suites/rebuild comparisons
passed again. The sealed final evidence supersedes baseline counts in
`docs/implementation/evidence/p05/rollback/`; copy/hash guards verify the
actual checkout before human review. See
`docs/implementation/P05_ROLLBACK.md` for the requirement/evidence matrix and
frontend-only deployment procedure. Human commit/push/PR and rollout remain gated.

### P07 durable analysis and execution authority — 2026-10-26

Use the existing private PostgreSQL database for bounded queued work, monotonic
lease tokens and conditional terminal commits. Keep one intake-to-finish deadline
across provider fallback, repair and SQL. A disconnect only detaches the observer;
it never retries model work. Explicit cancellation must reach the owned process
and active SQL, and capacity is released only after confirmed termination or a
conservative remote execution bound. An unconfirmed local exit quarantines its
slot. Expired running work becomes interrupted and requires explicit retry.

Protect the legacy query route through the same admission and execution service.
Select bounded follow-up questions and validated SQL server-side before the new
message sequence; exclude prior rows and internal reasoning. Authority is checked
throughout active work and replay. Stream only bounded lifecycle metadata and
reconcile by owned status reads when streaming fails. Disable cross-job cache
reuse until its isolation and benefit warrant a separate measured change.

Preserve the legacy final response shape while adding bounded provenance and
exact numeric sidecars to workspace results. Unknown metadata stays unknown.
Render and export exact cells as validated strings, and withhold visuals that
would change their values. Plotly remains P08. See
`docs/implementation/P07_DURABLE_ANALYSIS.md` for limits, evidence and migration
recovery constraints. User authorization covers the tested phase PR/release;
schema-5 deployment still requires fresh encrypted backup and green release gates.

### P09 finite preferences and separate persistence scopes — 2026-10-28

**Decision.** Replace the Settings placeholder with the accepted nine-category
structure and a finite presentation schema. Reuse `app.user_preferences` at
schema 5 for closed account snapshots with expected-revision compare-and-swap;
store bounded device choices separately under an owner-specific browser key.
Account/device writes remain independently confirmed, with explicit partial
failure and conflict recovery. Keep saved values, editable draft and effective
preview distinct. Appearance changes never rerun analysis or alter authority.

**Alternatives.** Unrestricted CSS/themes or arbitrary imported key/value maps;
automatic saves on every control change; one pretend atomic browser/server save;
last-writer-wins account updates; a new preference database or duplicated global
limiter; enabling future account/privacy/notification controls as UI-only toggles.

**Reasoning.** Finite Opal/light/system and Pearl/Sage/Slate/Amber presets support
reviewable text/focus/control combinations without executing imported content.
Only reviewed English interface and US/UK regional formats are advertised; a
bounded timezone menu does not relabel or convert source currency. Device text,
motion, contrast, layout and input choices should not silently overwrite another
device. Shared 60/account/minute workspace admission bounds existing records
across sessions/workers; it can throttle Settings during heavy workspace activity
and is not a measured capacity claim. A lost response must be reconciled with an
authoritative revision before retry; routine authentication refresh must not
silently rebase a dirty draft over newer device/account changes.

Portable JSON is versioned, at most 64 KiB and allowlisted on both client and
server. Duplicate/escaped-duplicate keys, excessive nesting, protected keys and
unsupported choices reject the whole proposal before preview. Import requires
comparison, Apply to draft and later Save. Export uses last-confirmed saved
values, optionally includes device values and excludes identity, credentials,
instructions, conversations, result data, consent and permission state. Future
or unknown stored choices are preserved read-only rather than dropped on write.

Server-unsupported model/style/language/instruction preferences and operational
account/security, notification and private-data actions remain explicitly
unavailable. P10/P11 must implement their actual services before enabling them.
No migration, new dependency or secret is required. This records an implementation
choice; final canonical/browser/security gates, phase review and any production
release are recorded separately in `implementation/P09_SETTINGS_PREFERENCES.md`.

## October 30: encrypted backups and recovery targets

The operator selected 30 days for encrypted-backup retention and approved a
24-hour recovery-point target and four-hour restoration target. These targets
require measured recovery evidence; they are not achieved guarantees. Backup
pruning remains disabled, and this decision deleted no existing backup.

The backup period does not set active-content or security/retirement-ledger
retention. Deletion reconciliation must cover every still-restorable older
backup, including legacy copies that have not physically aged out. The P11
privacy work and P13 release evidence must describe actual behavior.

The operator also explicitly authorized Aqua source/test-helper transfers and
necessary work on the existing verified Aqua server. Existing exclusions for
public Google audience changes, analytical grants, shared/Tiger DDL and real
provider/mail tests remain in force.

## November 5: bounded backend test batches

The hosted export checks exceeded the complete bank suite's 120-second deadline
on two attempts, while the same case inventory passed locally. The runner now
uses pytest's full default collection and four deterministic module batches per
dataset. Each batch has a fresh disposable database, the original CPU/memory/disk
limits and the same 120-second execution deadline. The known capacity case is
still verified separately; no test is retried or removed.

Extending the suite deadline or dropping slow cases would conceal the existing
budget failure. Batching instead retains every collected identity exactly once,
checks actual JUnit against that inventory and performs restore/dependency and
exact-cleanup checks for each pair. Pytest's successful subtest metadata does not
inflate unique-case counts. Failed commands retain progress and fixture metadata
so an individual stall remains diagnosable. This changes test orchestration only;
the hosted run must still pass before any merge or release.

## November 16: reviewed help before autonomous tool selection

The companion's first application capability is source-cited Aqua help and an
explicit closed choice between help and preparing a data-question draft. The
existing offline context/choice guards become the shared runtime implementation;
data analysis still enters the existing durable submission path and rechecks
current authority. Help uses current session guards and account admission, with
no analytical grant required, no provider call and no private history access.

A new generic agent loop, model-based intent classifier, vector help index or
automatic trend action would add unqualified work and ambiguous authority. The
small reviewed help snapshot instead provides useful guidance, exact source
revision citations and honest abstention with deterministic bounds. It retains
active/reviewed/superseded provenance and requires source review for promotion.
The separately typed feature policy defaults off. UI integration, complete
current-image checks and release qualification are separate checkpoints; the
rejected fine-tuned adapter and existing server model configuration stay unchanged.

## November 30: compile complete tied rankings before model generation

The grouped-ranking compiler answers an ordinary first-turn question directly
when it consumes the whole request and binds one authorized fact source, group
and measure without ambiguity. It is used only for peer-preserving rankings, so
every first-place and cutoff tie is kept, and rank membership stays separate
from presentation order. An explicitly scoped `From <source> where <conditions>,
<ranking>` form may add up to three numeric comparisons or inclusive ranges,
consumed completely, bound to unique visible numeric columns on that source and
applied before aggregation. Zero is an ordinary value; decimal literals have a
fixed lexical bound.

Filters it cannot bind, joins, dates, unrecognized connectors or trailing
clauses, and contextual follow-ups delegate the entire original question to the
existing planner; no shortened question is sent to the model. Every compiled
query still passes the SQL validator and existing worker limits, and turning
off answer-size rules turns this path off.

Alternative considered: the private development candidate also changed the
model reply schema to return a missing-source phrase. That part failed its
independent missing-source gate and changes the provider contract, so it is not
included here; the existing missing-source behaviour and all model and provider
settings are unchanged. Offline and fixture-database tests prove mechanical
contracts only; they do not establish ordinary-model language accuracy.
