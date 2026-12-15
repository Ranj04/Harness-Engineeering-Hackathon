"""FastAPI web service: POST /verdict (payment-gated), GET /health.

Never scrapes, never computes benchmarks inline — fair ranges come from
shared/benchmarks.py over ClickHouse rows. Every judged item carries the
source rows (URL + retrieved_at) its judgment was computed from. Items we
cannot source come back as unmapped / no_data — never a guess.

Abuse limits (each paid call spends Anthropic tokens and sends a Telegram
message): quote_text and X-Payment are size-capped, paid calls are rate
limited per client IP and globally, and upstream failures return clean
JSON errors instead of a 500.
"""

import asyncio
import json
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from adapters.notify import send_telegram
from adapters.payment import check_payment
from shared.benchmarks import compute_benchmarks
from shared.db import get_client
from shared.extract import extract_items
from shared.jobs import UNMAPPED

log = logging.getLogger("parts_oracle.web")

MAX_BODY_BYTES = 256 * 1024  # well above a 20,000-character quote, even JSON-escaped


class _BodyTooLarge(Exception):
    pass


class BodySizeLimit:
    """ASGI middleware: reject request bodies over max_bytes with 413 before
    they are buffered, using Content-Length and a running count of streamed bytes."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, scope, receive, send) -> None:
        response = JSONResponse(
            status_code=413,
            content={"error": "request too large",
                     "reason": f"Request bodies are limited to {self.max_bytes} bytes."},
        )
        await response(scope, receive, send)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope.get("headers") or []).get(b"content-length")
        if length is not None:
            try:
                too_large = int(length) > self.max_bytes
            except ValueError:
                too_large = True
            if too_large:
                return await self._reject(scope, receive, send)

        received = 0
        exceeded = started = False

        async def limited_receive():
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if exceeded and not started:
                return  # drop the app's error response; a 413 is sent below
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            pass
        if exceeded and not started:
            await self._reject(scope, receive, send)


app = FastAPI(title="The Parts Oracle")
app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

MAX_QUOTE_CHARS = 20_000
MAX_PAYMENT_HEADER_CHARS = 128


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, default)))
    except ValueError:
        return default


class RateLimiter:
    """In-memory sliding window: at most `per_client` paid calls per client and
    `global_limit` paid calls in total per `window_s` seconds. Per process only."""

    def __init__(self, per_client: int, global_limit: int, window_s: float = 60.0):
        self.per_client = per_client
        self.global_limit = global_limit
        self.window_s = window_s
        self._lock = threading.Lock()
        self._clients: dict[str, deque] = {}
        self._all: deque = deque()

    def _trim(self, q: deque, now: float) -> None:
        while q and now - q[0] >= self.window_s:
            q.popleft()

    def allow(self, client: str) -> tuple[bool, int]:
        """(allowed, retry_after_seconds). Records the call when allowed."""
        now = time.monotonic()
        with self._lock:
            self._trim(self._all, now)
            for key in [k for k, q in self._clients.items() if not q or now - q[-1] >= self.window_s]:
                del self._clients[key]
            q = self._clients.setdefault(client, deque())
            self._trim(q, now)
            for bucket, limit in ((q, self.per_client), (self._all, self.global_limit)):
                if len(bucket) >= limit:
                    return False, max(1, int(self.window_s - (now - bucket[0])) + 1)
            q.append(now)
            self._all.append(now)
            return True, 0


verdict_limiter = RateLimiter(
    per_client=_env_int("VERDICT_RATE_PER_CLIENT_PER_MIN", 5),
    global_limit=_env_int("VERDICT_RATE_GLOBAL_PER_MIN", 30),
)


def _error(status: int, error: str, reason: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": error, "reason": reason},
                        headers=headers)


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
    quote_text: str = Field(min_length=1, max_length=MAX_QUOTE_CHARS)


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
async def verdict(
    quote: QuoteIn, request: Request, x_payment: str | None = Header(default=None)
):
    if not quote.quote_text.strip():
        return _error(422, "invalid quote", "quote_text is blank")
    if x_payment is not None and len(x_payment) > MAX_PAYMENT_HEADER_CHARS:
        return _error(400, "invalid payment header",
                      f"X-Payment is longer than {MAX_PAYMENT_HEADER_CHARS} characters")

    try:
        gate = check_payment(x_payment)
    except (RuntimeError, NotImplementedError) as exc:
        log.warning("payment adapter unavailable: %s", exc)
        return _error(501, "payment unavailable",
                      "The configured payment mode is not available on this server.")
    if not gate["paid"]:
        return JSONResponse(
            status_code=402,
            content={"error": "payment required", "payment": gate["instructions"]},
        )

    allowed, retry_after = verdict_limiter.allow(request.client.host if request.client else "unknown")
    if not allowed:
        return _error(429, "rate limited", "Too many verdict requests; retry later.",
                      headers={"Retry-After": str(retry_after)})

    try:
        items, extraction_source = await asyncio.to_thread(
            _extract_with_cache_fallback, quote.quote_text
        )
    except Exception as exc:  # noqa: BLE001 — upstream failure, not a server bug
        log.warning("quote extraction failed: %s", str(exc)[:200])
        return _error(502, "extraction unavailable",
                      "Quote extraction failed upstream; no verdict was produced.")
    try:
        bench = await asyncio.to_thread(compute_benchmarks, get_client())
    except Exception as exc:  # noqa: BLE001
        log.warning("benchmark lookup failed: %s", str(exc)[:200])
        return _error(503, "benchmarks unavailable",
                      "Reference price data is unreachable; no verdict was produced.")
    if "error" in bench:
        return _error(503, "benchmarks unavailable", bench["error"])
    try:
        result = _judge(items, bench)
    except (KeyError, TypeError, ValueError) as exc:
        log.warning("extraction returned malformed items: %s", exc)
        return _error(502, "extraction unavailable",
                      "Quote extraction returned malformed items; no verdict was produced.")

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
