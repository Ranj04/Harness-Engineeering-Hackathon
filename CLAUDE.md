# CLAUDE.md — The Parts Oracle

## 1. Project in five lines
Autonomous agent: monitors real auto-parts prices on the open web → stores them in ClickHouse →
publishes cited fair-price reports to cited.md via Senso → sells sourced repair-quote verdicts
via an x402-paid endpoint, to humans and to other agents. Built for the Harness Engineering
Hackathon (June 2026): 3-minute demo, judged on Autonomy / Idea / Technical / Tool Use (3+) /
Presentation. Render Workflows is the autonomy spine (prize-mandatory).

**CURRENT PHASE: 7** — Phase 6 gate passed 2026-06-12 (2 unattended scheduled cycles
00:38Z + 00:42Z, live report heading advanced to 00:43 UTC, labeled cache fallback verified;
evidence: `docs/phase6_unattended_cycles.log`); advance this line only when the phase's
verify gate (section 5) passes, and update it in the same commit.

> Divergence note: the build plan was authored as `docs/parts_oracle_event_master_prompt.md`
> but that file is NOT in the repo. This file is the surviving record of it. Repo reality wins.

## 2. THE INTEGRITY RULE (top priority)
Verdicts and published fair ranges compute ONLY from really-retrieved rows. Every number
carries `source_url` + `retrieved_at`. When data is missing, output `unmapped` / `no_data` —
never guess. No invented prices, ever.

**Enforcement:** any code path that lets an LLM output a price, or lets modeled/cached data
masquerade as retrieved data, is a bug — regardless of whether it "works." The LLM extracts
and classifies; it never produces a number that ends up in a verdict or report.

## 3. Architecture map
Modules marked (planned) do not exist yet — create them only when their phase starts.

```
shared/jobs.py       Canonical 17 jobs + "unmapped" + PartsGeek product URLs.
                     SINGLE source of truth for job names. A job-name string literal
                     anywhere else in the repo is a bug.
shared/db.py         ClickHouse client factory — the one connection pattern.
shared/benchmarks.py Fair-range math from really-retrieved rows ONLY. Used by the
                     benchmark task now, the verdict endpoint later. ClickHouse gotchas
                     learned: never alias an aggregate back to its own column name
                     (ILLEGAL_AGGREGATION); always insert tz-AWARE datetimes
                     (clickhouse-connect reads naive as local time); ORDER BY-key
                     columns (e.g. price_history.retrieved_at) cannot be UPDATEd.
workflow/tasks.py    Render Workflow tasks only: monitor, benchmark, publish,
                     full_cycle. No web handlers, no payment logic.
web/main.py          FastAPI: POST /verdict (payment-gated), GET /health.
                     Never scrapes, never computes benchmarks inline; reads ClickHouse only.
shared/extract.py    Claude quote extraction (claude-sonnet-4-6, structured output,
                     enum from shared/jobs.py). Classifies only; never sources a number.
adapters/            senso.py, payment.py, notify.py (all live). ALL third-party
                     fragility (Senso, x402/CDP, Composio) quarantined here behind small
                     documented interfaces. Nothing outside adapters/ imports those SDKs
                     directly. senso.py mirrors the official CLI's HTTP calls
                     (apiv2.senso.ai/api/v1): find-or-create geo question ->
                     content-engine/publish with content_id reuse, so each cycle UPDATES
                     the one living cited.md article. Gist fallback labeled, needs
                     GITHUB_TOKEN.
buyer_agent/buy.py   Demo buyer: hits /verdict, gets 402, pays, prints cited verdict.
data/seed_load.py    Cowork CSVs -> ClickHouse day-zero seed. Prints real CSV headers
                     before mapping anything. Day-zero ONLY: drops + recreates all 4
                     tables — never re-run once price_history has live cycles.
data/                CSV drop zone; see data/README.md for expected files.
scripts/smoke.py     Phase 0 verify gate: pings every credential, PASS/FAIL/SKIP per service.
```

## 4. Hard rules
- Never bypass an adapter or inline a third-party SDK call outside `adapters/`.
- Never weaken the extraction schema: enum of 17 canonical jobs + `"unmapped"`; exclude TOTAL
  lines; never invent items. Model: `claude-sonnet-4-6` via the Anthropic SDK, structured output.
- Scraping etiquette is law: only the product URLs in `shared/jobs.py`; one fetch per URL per
  cycle; ~2s delay between fetches; real user-agent. On failure: log + degrade to last-known
  data; never crash the cycle; never retry-hammer.
- Fallbacks must be honest: simulated payments return `"mode": "simulated"`; the Gist fallback
  for Senso is labeled as a fallback in the published output. Never present a fallback as the
  real thing.
- Scope discipline: do not build ahead of CURRENT PHASE; do not "improve" adjacent code,
  formatting, or comments outside the task at hand. Every changed line traces to the current
  task.
- Secrets only via env (`.env` locally, Render env vars in deploy). Never hardcode, never
  commit. `.env` is gitignored — keep it that way.
- No new dependencies without need; no speculative abstractions; write the minimum code that
  passes the phase's verify gate.

## 5. Verify gates
An unmet gate means the phase is incomplete, even if the code exists. Re-run the gate after
any change touching that phase's code.

| Phase | Gate | How to check |
|---|---|---|
| 0 | Every filled credential PASSes; no FAIL lines | `python scripts/smoke.py` exits 0 |
| 1 | All 4 ClickHouse tables seeded from CSVs, every row has `source_url` | `python data/seed_load.py`, then row counts > 0 per table |
| 2 | `full_cycle` runs as a Render Workflow; `price_history` gains rows with `source_url` + `retrieved_at` | trigger full_cycle (sec. 6), query `price_history` for the new run |
| 3 | Extraction on a sample quote returns only enum jobs + `unmapped`, excludes TOTAL, invents nothing | run extraction on the cached sample quote, inspect JSON |
| 4 | Live cited.md report URL with citations on every number (or labeled Gist fallback) | open the published URL after `publish` |
| 5 | Telegram ping arrives on publish via Composio | trigger publish, check the chat |
| 6 | `buy.py`: 402 → pay → cited verdict JSON with receipt (mode labeled) | `python buyer_agent/buy.py` |
| 7 | Full 3-min demo dry run end-to-end on deployed services, no manual patching | run the demo script against Render |

## 6. Environment + commands
`.env` keys (template: `.env.example` — keep the two in sync):
- `ANTHROPIC_API_KEY` — quote extraction (`claude-sonnet-4-6`).
- `CH_HOST` / `CH_PORT=8443` / `CH_USER` / `CH_PASSWORD` / `CH_DATABASE=parts_oracle` —
  ClickHouse Cloud. (Note: it is `CH_PASSWORD`, not `CH_PASS`.)
- `SENSO_API_KEY` — cited.md publishing.
- `COMPOSIO_API_KEY` / `COMPOSIO_TELEGRAM_CHAT_ID` / `COMPOSIO_USER_ID` (connected-account
  owner) — notifications.
- `RENDER_API_KEY` — API-driven deploys/triggers.
- `PAYMENT_MODE=real|simulated` (+ `X402_WALLET_ADDRESS`, `CDP_API_KEY_ID`,
  `CDP_API_KEY_SECRET` when real). Default `simulated`.
- `ALLOW_SIMULATED_PAYMENTS` — simulated payments are refused when `RENDER` is set (deployed on
  Render) unless this is `true`; blank locally.
- `VERDICT_RATE_PER_CLIENT_PER_MIN=5` / `VERDICT_RATE_GLOBAL_PER_MIN=30` — paid `/verdict`
  rate limits (in-memory, per process: run one worker and one instance). Request bodies are
  capped at 256 KB and `quote_text` at 20,000 characters.
- `GITHUB_TOKEN` — Gist fallback for publishing (needs gist scope).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                      # fill keys
python scripts/smoke.py                   # Phase 0 gate
uvicorn web.main:app --reload             # web service, local (Phase 6)
# Workflow local task server (Render CLI v2.20.0 binary lives at .tools/render, gitignored;
# reinstall from github.com/render-oss/cli releases). Command after -- must be SEPARATE argv
# items (the CLI does not shell-split), and the entrypoint path must be absolute:
.tools/render workflows dev -o text --confirm -- "$PWD/.venv/bin/render-workflows" "workflow.tasks:app"
.tools/render workflows tasks list --local -o text                  # task ids
.tools/render workflows start full_cycle --local -o text --input='[]'   # trigger one cycle
.tools/render workflows tasks runs list <task-id> --local -o text   # run history
python buyer_agent/buy.py                 # demo buyer flow (Phase 6)
```

ClickHouse connection pattern (always): `clickhouse_connect.get_client(host=CH_HOST,
port=8443, username=CH_USER, password=CH_PASSWORD, secure=True)` — see `scripts/smoke.py:30`.

Tables (every fact row carries `source_url` + `retrieved_at`):
- `ref_parts` — part id/name, price, `source_url`, `retrieved_at` (seeded from retail_parts.csv).
- `ref_labor_rates` — region, hourly rate, `source_url`.
- `ref_labor_hours` — canonical job, book-hours low/high (a RANGE, not a point), `source_url`.
- `price_history` — product URL, price, `retrieved_at`, run id (appended each monitor cycle).

## 7. Demo-critical paths — DO NOT BREAK
Any change touching these requires re-running the relevant verify gate before commit.
1. `full_cycle` → live published report URL (monitor → benchmark → publish, cited end-to-end).
2. `buyer_agent/buy.py` → HTTP 402 → pay → cited verdict JSON → Telegram ping.
3. The cached sample-quote verdict (the no-network safety net for the live demo).

## 8. Decision log (append-only)
Append new entries with date + one-line rationale. Never rewrite or delete history.

- 2026-06-12 — All-in agent reframe around event verbs (publish / monitor / orchestrate /
  transact): the demo must show autonomy, not a dashboard.
- 2026-06-12 — Render Workflows as the spine: prize-mandatory, and it is the autonomy story.
- 2026-06-12 — Senso and x402 behind adapters with honest fallbacks: first-touched-today
  platforms never sit unguarded on the critical path.
- 2026-06-12 — SLM excluded from the event build: no judging criterion rewards it.
- 2026-06-12 — PartsGeek as the scrape target: static HTML, verified parseable.
- 2026-06-12 — Verdicts are ranges, not points: labor hours are reference ranges, so a point
  estimate would fake precision the sources don't have.

---
If this file conflicts with code reality, code reality wins — fix this file in the same commit.
