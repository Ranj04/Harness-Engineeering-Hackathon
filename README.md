# The Parts Oracle

An autonomous agent that monitors real auto-parts prices on the open web, publishes living
**cited** fair-price reports (Senso / cited.md), and sells sourced repair-quote verdicts via
x402 — to humans and to other agents.

**Integrity rule:** every published number traces to a really-retrieved source row
(URL + retrieved_at). No data → `unmapped` / `no_data`. Never a guess.

## Stack (Harness Engineering Hackathon, June 2026)
- **Render Workflows** — scheduled monitor → benchmark → publish loop (the autonomy backbone)
- **ClickHouse Cloud** — price history + benchmarks
- **Anthropic** (`claude-sonnet-4-6`) — quote extraction (enum-locked, never invents items)
- **Senso** — cited.md report publishing (fallback: public GitHub Gist)
- **Composio** — Telegram/Gmail notifications
- **x402** — paid `/verdict` endpoint (fallback: clearly-labeled simulated receipts)

## Layout
```
shared/jobs.py       # canonical 17 jobs + PartsGeek product URLs
workflow/tasks.py    # Render Workflow: monitor, benchmark, publish, full_cycle
web/main.py          # FastAPI: POST /verdict (x402-gated), GET /health
adapters/            # senso.py, payment.py, notify.py (thin, honest fallbacks)
buyer_agent/buy.py   # demo buyer: pays x402, gets a cited verdict
data/seed_load.py    # Cowork CSVs -> ClickHouse day-zero seed
scripts/smoke.py     # Phase 0 credential smoke test
```

## Quick start
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill keys
python scripts/smoke.py
```
