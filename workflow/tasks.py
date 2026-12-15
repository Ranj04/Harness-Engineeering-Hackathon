"""Render Workflow tasks: monitor, benchmark, publish, full_cycle.

Run via the Render CLI local task server (per docs/workflows-local-development):

    .tools/render workflows dev -o text --confirm -- "$PWD/.venv/bin/render-workflows" "workflow.tasks:app"
    .tools/render workflows start full_cycle --local -o text --input='[]'

No web handlers, no payment logic here — Workflow tasks only.

Scraping etiquette (law): only shared/jobs.py product URLs, one fetch per URL
per cycle, ~2s spacing between fetches GLOBALLY (monitor_prices pre-assigns
each URL a time slot so parallel subtasks never burst), real browser
user-agent. On any failure: log and continue — last-known prices in
price_history keep benchmarks alive; the cycle never crashes.
"""

import asyncio
import json
import re
from datetime import datetime, timezone

import requests
from render import TaskContext, Workflows

from shared.benchmarks import compute_benchmarks as compute_from_db
from shared.db import DB, get_client
from shared.jobs import PRODUCT_URLS

app = Workflows()

FETCH_SPACING_S = 2.0
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
LDJSON_RE = re.compile(
    r'<script type="application/ld\+json">(.*?)</script>', re.DOTALL
)
PRICE_FALLBACK_RE = re.compile(r'"price"\s*:\s*"(\d+\.\d{2})"')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_price(html: str) -> float | None:
    """Price from JSON-LD Product offers; regex fallback. None means unparseable."""
    for block in LDJSON_RE.findall(html):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "Product":
                offers = item.get("offers") or {}
                price = (offers[0] if isinstance(offers, list) else offers).get("price")
                if price is not None:
                    return float(price)
    m = PRICE_FALLBACK_RE.search(html)
    return float(m.group(1)) if m else None


def _fetch_price(url: str) -> float | None:
    resp = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
        timeout=20,
    )
    if not resp.ok:
        print(f"[{_now()}] fetch HTTP {resp.status_code}: {url} — keeping last-known")
        return None
    price = _parse_price(resp.text)
    if price is None:
        print(f"[{_now()}] parse failed: {url} — keeping last-known")
    return price


@app.task
async def monitor_job(ctx: TaskContext, job: str, url_delays: list, run_id: str) -> dict:
    """Fetch this job's product URLs at pre-assigned time slots; insert retrieved rows."""
    fetched, failed = [], 0
    started = asyncio.get_event_loop().time()
    for url, delay in url_delays:
        wait = delay - (asyncio.get_event_loop().time() - started)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            price = await asyncio.to_thread(_fetch_price, url)
        except Exception as exc:  # noqa: BLE001 — degrade, never die
            print(f"[{_now()}] fetch error {url}: {str(exc)[:100]} — keeping last-known")
            price = None
        if price is None:
            failed += 1
            continue
        # tz-aware: clickhouse-connect misreads naive datetimes as local time
        retrieved_at = datetime.now(timezone.utc)
        fetched.append((url, price, retrieved_at))
        print(f"[{_now()}] {job}: ${price:.2f} <- {url}")

    if fetched:
        client = get_client()
        client.insert(
            f"{DB}.price_history",
            [(job, p, u, t, run_id) for u, p, t in fetched],
            column_names=["job", "parts_price", "source_url", "retrieved_at", "run_id"],
        )
        client.insert(
            f"{DB}.ref_parts",
            [(job, p, "2018 Honda Civic", "PartsGeek", u, t) for u, p, t in fetched],
            column_names=["job", "parts_price", "vehicle", "source", "source_url", "retrieved_at"],
        )
    return {"job": job, "fetched": len(fetched), "failed": failed}


@app.task
async def monitor_prices(ctx: TaskContext) -> dict:
    """Fan out one parallel monitor_job per part-based job.

    Every (job, url) pair gets a global time slot FETCH_SPACING_S apart, so the
    parallel subtasks together still hit PartsGeek at ~one request per 2s.
    """
    run_id = "run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    slot = 0
    assignments: list[tuple[str, list]] = []
    for job, urls in PRODUCT_URLS.items():
        url_delays = []
        for url in urls:
            url_delays.append([url, slot * FETCH_SPACING_S])
            slot += 1
        assignments.append((job, url_delays))

    print(f"[{_now()}] monitor_prices {run_id}: {len(assignments)} parallel jobs, "
          f"{slot} URLs, one fetch per {FETCH_SPACING_S}s")
    results = await asyncio.gather(
        *(ctx.run(monitor_job, job, url_delays, run_id) for job, url_delays in assignments)
    )
    fetched = sum(r["fetched"] for r in results)
    failed = sum(r["failed"] for r in results)
    print(f"[{_now()}] monitor_prices {run_id}: {fetched} prices retrieved, {failed} kept last-known")
    return {"run_id": run_id, "jobs": len(results), "fetched": fetched, "failed": failed}


@app.task
async def compute_benchmarks(ctx: TaskContext) -> dict:
    """Fair ranges from freshly-retrieved ClickHouse rows (shared/benchmarks.py)."""
    bench = await asyncio.to_thread(compute_from_db, get_client())
    if "error" in bench:
        print(f"[{_now()}] compute_benchmarks: {bench['error']} — nothing to publish this cycle")
        return bench
    ok = [j for j, e in bench["jobs"].items() if e["status"] == "ok"]
    drifts = {j: e["drift_pct_since_prev_run"] for j, e in bench["jobs"].items()
              if "drift_pct_since_prev_run" in e}
    print(f"[{_now()}] compute_benchmarks: {len(ok)} jobs with full fair ranges, "
          f"rate ${bench['labor_rate']:.2f}/hr")
    for j, d in drifts.items():
        print(f"[{_now()}]   drift: {j} parts {d:+.1f}% since previous run")
    return bench


def _render_report(bench: dict) -> str:
    """Markdown fair-price report. Every number cites source_url + retrieved_at."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rate = bench["labor_rate"]
    lines = [
        f"# Fair-Price Report: 2018 Honda Civic Repairs — {today}",
        "",
        "**How to read this:** every dollar figure below was retrieved from a real,",
        "linked source at the stated time — live PartsGeek retail listings for parts,",
        "published reference ranges for labor hours, and a 2025 industry survey for the",
        f"national shop rate (**${rate:.2f}/hr**, [source]({bench['labor_rate_source_url']})).",
        "Fair ranges are *ranges* because the sources are ranges; nothing here is",
        "modeled, estimated, or invented. Jobs we cannot source are marked honestly.",
        "",
    ]
    for job, e in bench["jobs"].items():
        lines.append(f"## {job}")
        if e["status"] == "no_data":
            lines.append("`no_data` — no sourced labor hours for this job; no judgment offered.\n")
            continue
        h = e["hours"]
        if e["status"] == "labor_only":
            lines.append(
                f"**Fair labor range: ${e['fair_low']:.2f}–${e['fair_high']:.2f}** "
                f"(no parts component — no retail listings tracked for this service)."
            )
        else:
            n = len(e["parts_sources"])
            lines.append(
                f"**Fair range: ${e['fair_low']:.2f}–${e['fair_high']:.2f}** "
                f"(parts ${e['parts_low']:.2f}–${e['parts_high']:.2f} across {n} "
                f"source{'s' if n != 1 else ''} + labor)."
            )
            if "drift_pct_since_prev_run" in e:
                d = e["drift_pct_since_prev_run"]
                note = f"{d:+.1f}% since the previous cycle" if d else "unchanged since the previous cycle"
                lines.append(f"Parts price drift: {note}.")
            lines.append("Parts sources:")
            for s in e["parts_sources"]:
                lines.append(
                    f"- ${s['price']:.2f} — [{s['source_url']}]({s['source_url']}) "
                    f"(retrieved {s['retrieved_at']} UTC)"
                )
        lines.append(
            f"Labor: {h['low']:.1f}–{h['high']:.1f} book-hours "
            f"([source]({h['source_url']})) × ${rate:.2f}/hr "
            f"([source]({bench['labor_rate_source_url']}))."
        )
        lines.append("")
    lines += [
        "---",
        "",
        "*Report generated autonomously by The Parts Oracle each monitoring cycle.*",
        "",
        "*Powered by Senso — your AI-searchable knowledge base.*",
    ]
    return "\n".join(lines)


@app.task
async def publish_report(ctx: TaskContext, benchmarks: dict) -> dict:
    """Render the cited fair-price report and publish via adapters/senso.py."""
    from adapters.senso import PublishError, publish_report as publish

    if "error" in benchmarks:
        print(f"[{_now()}] publish_report skipped (cycle continues): {benchmarks['error']}")
        return {"url": None, "mode": "skipped", "error": benchmarks["error"]}
    markdown = _render_report(benchmarks)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    title = f"Fair-Price Report: 2018 Honda Civic Repairs ({today})"
    summary = (
        "Live, fully-cited fair-price ranges for common 2018 Honda Civic repairs, "
        "recomputed each cycle from retrieved PartsGeek listings and sourced labor data."
    )
    try:
        result = await asyncio.to_thread(publish, markdown, title, summary)
    except PublishError as exc:
        print(f"[{_now()}] publish_report FAILED (cycle continues): {exc}")
        return {"url": None, "mode": "failed", "error": str(exc)[:300]}
    print(f"[{_now()}] publish_report [{result['mode']}]: {result['url']}")
    return result


@app.task
async def full_cycle(ctx: TaskContext) -> dict:
    """The autonomy spine: monitor -> benchmark -> publish, chained as subtasks."""
    started = _now()
    print(f"[{started}] full_cycle: start")
    monitored = await ctx.run(monitor_prices)
    benchmarks = await ctx.run(compute_benchmarks)
    published = await ctx.run(publish_report, benchmarks)
    finished = _now()
    print(f"[{finished}] full_cycle: done")
    return {
        "started": started,
        "finished": finished,
        "monitored": monitored,
        "published": published,
        "benchmark_jobs_ok": sum(
            1 for e in benchmarks["jobs"].values() if e["status"] == "ok"
        ),
    }
