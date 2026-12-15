"""Phase 1: Cowork CSVs -> ClickHouse day-zero seed.

Prints the real CSV headers before mapping anything. Drops + recreates the
four tables (day-zero seed only — do NOT re-run after Phase 2 starts
appending live monitor cycles to price_history, it would wipe them).
Every fact row carries source_url + retrieved_at. Unrecognized job names
are logged and skipped, never guessed.
"""

import csv
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import clickhouse_connect
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.jobs import CANONICAL_JOBS, UNMAPPED, normalize_job  # noqa: E402

load_dotenv()

DATA_DIR = Path(__file__).resolve().parent
DB = os.getenv("CH_DATABASE", "parts_oracle")

HOURS_RE = re.compile(r"labor_hours=(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?))?")
VEHICLE_RE = re.compile(r"Ref vehicle ([^;]+);")

TABLES = {
    "ref_parts": f"""
        CREATE TABLE {DB}.ref_parts (
            job String, parts_price Float32, vehicle String,
            source String, source_url String, retrieved_at DateTime
        ) ENGINE = MergeTree ORDER BY (job, source_url)
    """,
    "ref_labor_rates": f"""
        CREATE TABLE {DB}.ref_labor_rates (
            region String, hourly_rate Float32,
            source String, source_url String, retrieved_at DateTime
        ) ENGINE = MergeTree ORDER BY region
    """,
    "ref_labor_hours": f"""
        CREATE TABLE {DB}.ref_labor_hours (
            job String, hours_low Float32, hours_high Float32,
            source String, source_url String, retrieved_at DateTime
        ) ENGINE = MergeTree ORDER BY job
    """,
    "price_history": f"""
        CREATE TABLE {DB}.price_history (
            job String, parts_price Float32, source_url String,
            retrieved_at DateTime, run_id String
        ) ENGINE = MergeTree ORDER BY (job, retrieved_at)
    """,
}


def read_csv(name: str) -> list[dict]:
    path = DATA_DIR / name
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        print(f"\n{name} headers: {reader.fieldnames}")
        return list(reader)


def to_dt(date_str: str) -> datetime:
    # tz-aware: clickhouse-connect misreads naive datetimes as local time
    return datetime.strptime(date_str.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)


def norm_or_log(raw: str, ctx: str) -> str | None:
    job = normalize_job(raw)
    if job == UNMAPPED:
        print(f"  MISS [{ctx}] unrecognized job: {raw!r} — row skipped")
        return None
    return job


def main() -> int:
    parts_rows = read_csv("retail_parts.csv")
    rates_rows = read_csv("labor_rates.csv")
    hours_rows = read_csv("labor_hours.csv")

    client = clickhouse_connect.get_client(
        host=os.getenv("CH_HOST"),
        port=int(os.getenv("CH_PORT", "8443")),
        username=os.getenv("CH_USER", "default"),
        password=os.getenv("CH_PASSWORD", ""),
        secure=True,
    )
    client.command(f"CREATE DATABASE IF NOT EXISTS {DB}")
    for name, ddl in TABLES.items():
        client.command(f"DROP TABLE IF EXISTS {DB}.{name}")
        client.command(ddl)

    # ref_parts + price_history (seed run) from retail_parts.csv
    parts, history = [], []
    for r in parts_rows:
        job = norm_or_log(r["job"], "retail_parts")
        if not job:
            continue
        m = VEHICLE_RE.search(r["notes"])
        vehicle = m.group(1).strip() if m else ""
        dt = to_dt(r["retrieved_date"])
        price = float(r["parts_price"])
        parts.append((job, price, vehicle, r["source"], r["source_url"], dt))
        history.append((job, price, r["source_url"], dt, "seed"))
    client.insert(f"{DB}.ref_parts", parts,
                  column_names=["job", "parts_price", "vehicle", "source", "source_url", "retrieved_at"])
    client.insert(f"{DB}.price_history", history,
                  column_names=["job", "parts_price", "source_url", "retrieved_at", "run_id"])

    # ref_labor_rates from labor_rates.csv (region rows, no job column)
    rates = [(r["region"].strip(), float(r["labor_price"]), r["source"], r["source_url"],
              to_dt(r["retrieved_date"])) for r in rates_rows]
    client.insert(f"{DB}.ref_labor_rates", rates,
                  column_names=["region", "hourly_rate", "source", "source_url", "retrieved_at"])

    # ref_labor_hours from labor_hours.csv — hours range lives in notes as labor_hours=X[-Y]
    hours = []
    for r in hours_rows:
        job = norm_or_log(r["job"], "labor_hours")
        if not job:
            continue
        m = HOURS_RE.search(r["notes"])
        if not m:
            print(f"  MISS [labor_hours] no labor_hours= in notes for {job!r} — row skipped")
            continue
        low = float(m.group(1))
        high = float(m.group(2)) if m.group(2) else low
        hours.append((job, low, high, r["source"], r["source_url"], to_dt(r["retrieved_date"])))
    client.insert(f"{DB}.ref_labor_hours", hours,
                  column_names=["job", "hours_low", "hours_high", "source", "source_url", "retrieved_at"])

    # Verify gate: counts + every row has a source_url
    print("\n=== Row counts (CSV data rows -> table rows) ===")
    expected = {"ref_parts": len(parts_rows), "ref_labor_rates": len(rates_rows),
                "ref_labor_hours": len(hours_rows), "price_history": len(parts_rows)}
    ok = True
    for t, exp in expected.items():
        n = client.query(f"SELECT count() FROM {DB}.{t}").result_rows[0][0]
        missing = client.query(f"SELECT count() FROM {DB}.{t} WHERE source_url = ''").result_rows[0][0]
        status = "OK" if (n == exp and missing == 0) else "MISMATCH"
        ok = ok and status == "OK"
        print(f"  {t:<17} {n}/{exp} rows, {missing} missing source_url  [{status}]")

    # Coverage map per canonical job
    parts_by_job = dict(client.query(
        f"SELECT job, count() FROM {DB}.ref_parts GROUP BY job").result_rows)
    hours_jobs = {r[0] for r in client.query(f"SELECT DISTINCT job FROM {DB}.ref_labor_hours").result_rows}
    natl = client.query(
        f"SELECT hourly_rate FROM {DB}.ref_labor_rates WHERE region = 'US National average'").result_rows
    print(f"\n=== Coverage map (national rate: {'$%.2f/hr' % natl[0][0] if natl else 'MISSING'}) ===")
    print(f"  {'job':<30} parts  hours")
    demo_safe = 0
    for job in CANONICAL_JOBS:
        p = parts_by_job.get(job, 0)
        h = "yes" if job in hours_jobs else "NO"
        full = p > 0 and h == "yes"
        demo_safe += full
        print(f"  {job:<30} {p:>5}  {h:<4} {'<- demo-safe' if full else ''}")
    print(f"\n  {demo_safe} jobs fully covered (parts + hours + national rate)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
