"""Fair-range benchmarks computed ONLY from really-retrieved ClickHouse rows.

Used by the benchmark workflow task now and the verdict endpoint later.
Every number traces to source rows; jobs without data get no_data, never a guess.
"""

from shared.db import DB
from shared.jobs import CANONICAL_JOBS

NATIONAL = "US National average"


def compute_benchmarks(client) -> dict:
    """Fair range per job: min/max current parts price + national rate x book-hours range.

    "Current" parts price = the latest retrieved row per (job, source_url) in
    price_history. Drift compares each job's average parts price in its latest
    run against the run before it.
    """
    rate_rows = client.query(
        f"SELECT hourly_rate, source_url FROM {DB}.ref_labor_rates WHERE region = %(r)s",
        parameters={"r": NATIONAL},
    ).result_rows
    if not rate_rows:
        return {"error": "no_data: national labor rate missing", "jobs": {}}
    rate, rate_url = float(rate_rows[0][0]), rate_rows[0][1]

    hours = {
        r[0]: {"low": float(r[1]), "high": float(r[2]), "source_url": r[3]}
        for r in client.query(
            f"SELECT job, hours_low, hours_high, source_url FROM {DB}.ref_labor_hours"
        ).result_rows
    }

    # Latest price per (job, source_url) + when it was retrieved.
    current = client.query(
        f"""SELECT job, source_url,
                   argMax(parts_price, retrieved_at) AS price,
                   max(retrieved_at) AS last_seen
            FROM {DB}.price_history GROUP BY job, source_url"""
    ).result_rows

    parts: dict[str, list[dict]] = {}
    for job, url, price, retrieved_at in current:
        parts.setdefault(job, []).append(
            {"price": float(price), "source_url": url, "retrieved_at": str(retrieved_at)}
        )

    # Per-job average price of the two most recent runs -> drift note.
    run_avgs = client.query(
        f"""SELECT job, run_id, avg(parts_price) AS avg_price, max(retrieved_at) AS at
            FROM {DB}.price_history GROUP BY job, run_id ORDER BY job, at DESC"""
    ).result_rows
    drift: dict[str, float] = {}
    by_job: dict[str, list] = {}
    for job, run_id, avg_price, at in run_avgs:
        by_job.setdefault(job, []).append(float(avg_price))
    for job, avgs in by_job.items():
        if len(avgs) >= 2 and avgs[1] > 0:
            drift[job] = round((avgs[0] - avgs[1]) / avgs[1] * 100, 1)

    jobs: dict[str, dict] = {}
    for job in CANONICAL_JOBS:
        h = hours.get(job)
        p = parts.get(job, [])
        entry: dict = {
            "labor_rate": rate,
            "labor_rate_source_url": rate_url,
            "hours": h,
            "parts_sources": p,
        }
        if h is None:
            entry["status"] = "no_data"
            jobs[job] = entry
            continue
        labor_low = round(rate * h["low"], 2)
        labor_high = round(rate * h["high"], 2)
        if p:
            prices = [s["price"] for s in p]
            entry.update(
                status="ok",
                parts_low=min(prices),
                parts_high=max(prices),
                fair_low=round(min(prices) + labor_low, 2),
                fair_high=round(max(prices) + labor_high, 2),
            )
            if job in drift:
                entry["drift_pct_since_prev_run"] = drift[job]
        else:
            # Service-only job: labor component only, parts honestly absent.
            entry.update(status="labor_only", fair_low=labor_low, fair_high=labor_high)
        jobs[job] = entry

    return {"labor_rate": rate, "labor_rate_source_url": rate_url, "jobs": jobs}
