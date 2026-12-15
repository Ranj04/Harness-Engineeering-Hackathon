# The Parts Oracle

An autonomous agent that monitors real auto-parts prices on the open web, publishes living
**cited** fair-price reports, and **sells** sourced repair-quote verdicts over a paid endpoint —
to humans and to other agents.

**Live report (refreshed by the agent every cycle):**
https://cited.md/article/fair-price-report-2018-honda-civic-repairs-2026-06-12

## The integrity rule

Verdicts and published fair ranges compute **only** from really-retrieved rows. Every number
carries `source_url` + `retrieved_at`. When data is missing the answer is `unmapped` / `no_data`
— never a guess. The LLM extracts and classifies; it never produces a price. Simulated payments
say `"mode": "simulated"`; fallback publications say they are fallbacks. No invented numbers,
ever.

## Architecture

```
            ┌─────────────────────── Render Workflows (local task server) ──────────────────────┐
 schedule ► │ full_cycle:  monitor_prices ──► compute_benchmarks ──► publish_report             │
            │              (10 parallel        (fair ranges from      (cited markdown ──► Senso │
            │               monitor_job         retrieved rows         ──► cited.md, Gist       │
            │               subtasks, 26        + drift vs prior       fallback labeled)        │
            │               PartsGeek URLs,     cycle)                                          │
            │               ~2s global spacing)                                                 │
            └────────────────┬──────────────────────┬──────────────────────────────────────────┘
                             ▼                      ▼
                      ClickHouse Cloud (ref_parts / ref_labor_rates / ref_labor_hours /
                      price_history — every fact row carries source_url + retrieved_at)
                             ▲
                             │ reads only
 buyer agent ──► POST /verdict (FastAPI) ── 402 x402-style gate ──► Claude extraction
 (buy.py)        pays, gets cited verdict     (simulated, labeled)   (claude-sonnet-4-6,
                 + receipt                                            enum-locked, never invents)
                             │
                             └──► Composio ──► Telegram ping (the agent acting outward)
```

## Sponsor tools (all load-bearing)

| Tool | Role |
|---|---|
| **Render Workflows** | The autonomy spine: chained `full_cycle` task with parallel `monitor_job` fan-out, on the Render CLI local task server (see Render note below) |
| **Senso / cited.md** | Publishes the living fair-price report; each cycle updates the same article |
| **ClickHouse Cloud** | Provenance-tagged price store; benchmarks compute from it and only it |
| **Anthropic** | `claude-sonnet-4-6` structured-output quote extraction (17-job enum + `unmapped`) |
| **Composio** | Telegram verdict notifications |

Payment rail: x402-style 402 flow behind `adapters/payment.py` — currently simulated with labeled
receipts; the real x402/CDP rail swaps in behind the same adapter without touching the endpoint.

## Render note (eligibility)

Render signup was blocked by a card-verification failure at the event; the Render judge's
instruction was to **record a demo on local and submit it** (the screenshot of that exchange was
not committed to this repo).
The workflow code is built on the real Render Workflows SDK (`render` 1.x, formerly `render_sdk`:
`Workflows` app, `@app.task`, subtask chaining via `ctx.run`) and runs on Render's documented
**local task server** (`render workflows dev`). The repo is deploy-ready — env-var config, clean
entrypoint — so a cloud deploy is a no-op if access unblocks.

## Run it

Requirements: Python 3.11–3.15, and the Render CLI binary (v2.20.0) downloaded into `.tools/`
for the workflow task server (it is gitignored; see CLAUDE.md section 6).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                  # fill keys
python scripts/smoke.py                               # credential check

# day-zero seed (once — drops/recreates tables, never re-run after live cycles)
python data/seed_load.py

# workflow task server (terminal 1) — Render CLI binary in .tools/, see CLAUDE.md
.tools/render workflows dev -o text --confirm -- "$PWD/.venv/bin/render-workflows" "workflow.tasks:app"

# unattended cycles (terminal 2) — the autonomy evidence
RENDER_USE_LOCAL_DEV=true python scripts/scheduler.py --interval-min 10

# paid verdict endpoint (terminal 3)
uvicorn web.main:app --port 8000

# the kill shot (terminal 4): 402 -> pay -> cited verdict -> Telegram ping
python buyer_agent/buy.py

# offline tests (no network, no paid calls)
pip install -r requirements-dev.txt && python -m pytest
```

`/verdict` limits: request bodies are capped at 256 KB and `quote_text` at 20,000 characters,
paid calls are rate limited per client and globally (`VERDICT_RATE_PER_CLIENT_PER_MIN`,
`VERDICT_RATE_GLOBAL_PER_MIN`), and simulated payments are refused when deployed on Render unless
`ALLOW_SIMULATED_PAYMENTS=true`. The rate limits are held in memory per process, so run a single
uvicorn worker and a single instance; more workers multiply the limits.

Demo safety nets: `data/cached_sample_extraction.json` (used automatically — and labeled — if
Claude is unreachable for the exact sample quote) and `data/cached_sample_verdict.json` (a full
pre-run verdict for offline display).
