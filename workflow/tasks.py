"""Render Workflow tasks: monitor, benchmark, publish, full_cycle.

Phase 2 skeleton — tasks are logging stubs; real logic arrives in Phases 3-4.
Run via the Render CLI local task server (per docs/workflows-local-development):

    .tools/render workflows dev -- ".venv/bin/render-workflows workflow.tasks:app"
    .tools/render workflows tasks list --local
    .tools/render workflows start <task> --local

No web handlers, no payment logic here — Workflow tasks only.
"""

import asyncio
from datetime import datetime, timezone

from render_sdk import Workflows

from shared.jobs import PRODUCT_URLS

app = Workflows()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@app.task
async def monitor_job(job: str) -> dict:
    """Stub: will fetch this job's PartsGeek product URLs and insert prices."""
    urls = PRODUCT_URLS.get(job, [])
    print(f"[{_now()}] monitor_job({job!r}): {len(urls)} product URLs (stub, no fetch)")
    return {"job": job, "urls": len(urls), "fetched": 0, "stub": True}


@app.task
async def monitor_prices() -> dict:
    """Stub: fans out one parallel monitor_job subtask per part-based job."""
    jobs = list(PRODUCT_URLS)
    print(f"[{_now()}] monitor_prices: spawning {len(jobs)} parallel monitor_job subtasks")
    results = await asyncio.gather(*(monitor_job(j) for j in jobs))
    print(f"[{_now()}] monitor_prices: {len(results)} subtasks done")
    return {"jobs": len(results), "stub": True}


@app.task
async def compute_benchmarks() -> dict:
    """Stub: will compute fair ranges from ClickHouse rows (parts + rate x hours)."""
    print(f"[{_now()}] compute_benchmarks: (stub, no ClickHouse read)")
    return {"benchmarks": 0, "stub": True}


@app.task
async def publish_report() -> dict:
    """Stub: will render the cited report and publish via adapters/senso.py."""
    print(f"[{_now()}] publish_report: (stub, nothing published)")
    return {"url": None, "stub": True}


@app.task
async def full_cycle() -> dict:
    """The autonomy spine: monitor -> benchmark -> publish, chained as subtasks."""
    started = _now()
    print(f"[{started}] full_cycle: start")
    monitored = await monitor_prices()
    benchmarks = await compute_benchmarks()
    published = await publish_report()
    finished = _now()
    print(f"[{finished}] full_cycle: done")
    return {
        "started": started,
        "finished": finished,
        "monitored": monitored,
        "benchmarks": benchmarks,
        "published": published,
        "stub": True,
    }
