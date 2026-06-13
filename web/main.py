"""FastAPI web service: POST /verdict (payment-gated), GET /health.

Never scrapes, never computes benchmarks inline — fair ranges come from
shared/benchmarks.py over ClickHouse rows. Every judged item carries the
source rows (URL + retrieved_at) its judgment was computed from. Items we
cannot source come back as unmapped / no_data — never a guess.
"""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from adapters.notify import send_telegram
from adapters.payment import check_payment
from shared.benchmarks import compute_benchmarks
from shared.db import get_client
from shared.extract import extract_items
from shared.jobs import UNMAPPED

app = FastAPI(title="The Parts Oracle")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _extract_with_cache_fallback(quote_text: str) -> tuple[list[dict], str]:
    """Claude extraction; if it fails AND the quote is the known demo sample,
    fall back to the pre-run cached extraction — labeled, never silent."""
    try:
        return extract_items(quote_text), "claude"
    except Exception:
        sample = (DATA_DIR / "sample_quote.txt").read_text()
        if quote_text.strip() == sample.strip():
            cached = json.loads((DATA_DIR / "cached_sample_extraction.json").read_text())
            return cached["items"], "cache_fallback"
        raise


class QuoteIn(BaseModel):
    quote_text: str


def _judge(items: list[dict], bench: dict) -> dict:
    judged = []
    fair_low_total = fair_high_total = judged_quoted_total = 0.0
    for item in items:
        job, quoted = item["job"], float(item["quoted_price"])
        entry = {
            "description": item["description"],
            "job": job,
            "quoted_price": quoted,
        }
        if job == UNMAPPED:
            entry["status"] = "unmapped"
            entry["note"] = "Not a job this oracle tracks — no judgment offered."
            judged.append(entry)
            continue
        b = bench["jobs"].get(job)
        if b is None or b["status"] == "no_data":
            entry["status"] = "no_data"
            entry["note"] = "No sourced reference data for this job."
            judged.append(entry)
            continue

        provenance = {
            "labor_rate": b["labor_rate"],
            "labor_rate_source_url": b["labor_rate_source_url"],
            "hours": b["hours"],
            "parts_sources": b["parts_sources"],
        }
        entry["fair_low"], entry["fair_high"] = b["fair_low"], b["fair_high"]
        entry["provenance"] = provenance
        judged_quoted_total += quoted
        fair_low_total += b["fair_low"]
        fair_high_total += b["fair_high"]

        if b["status"] == "labor_only":
            entry["status"] = "inspection"
            entry["note"] = (
                "Labor-only fair range (no parts listings tracked for this service) — "
                "cannot fully verify; treat the comparison as indicative."
            )
        elif quoted <= b["fair_high"]:
            entry["status"] = "verified"
        else:
            entry["status"] = "flagged"
            entry["pct_over_fair_high"] = round((quoted - b["fair_high"]) / b["fair_high"] * 100, 1)
        judged.append(entry)

    counts: dict[str, int] = {}
    for e in judged:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    return {
        "items": judged,
        "status_counts": counts,
        "judged_quoted_total": round(judged_quoted_total, 2),
        "fair_total_low": round(fair_low_total, 2),
        "fair_total_high": round(fair_high_total, 2),
    }


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "parts-oracle"}


@app.post("/verdict")
async def verdict(quote: QuoteIn, x_payment: str | None = Header(default=None)):
    gate = check_payment(x_payment)
    if not gate["paid"]:
        return JSONResponse(
            status_code=402,
            content={"error": "payment required", "payment": gate["instructions"]},
        )

    items, extraction_source = await asyncio.to_thread(
        _extract_with_cache_fallback, quote.quote_text
    )
    bench = await asyncio.to_thread(compute_benchmarks, get_client())
    result = _judge(items, bench)

    flagged = result["status_counts"].get("flagged", 0)
    summary = (
        f"Parts Oracle verdict: quoted ${result['judged_quoted_total']:.2f} on judged items "
        f"vs fair ${result['fair_total_low']:.2f}-{result['fair_total_high']:.2f} "
        f"({flagged} flagged, {result['status_counts'].get('verified', 0)} verified)"
    )
    notify = await asyncio.to_thread(send_telegram, summary)

    return {
        "verdict": result,
        "summary": summary,
        "receipt": gate["receipt"],
        "notified": notify,
        "extraction_source": extraction_source,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
