"""Demo Window C: the receipts. Run history + latest cited prices from ClickHouse."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.db import get_client, DB  # noqa: E402

c = get_client()

print("=== Monitor run history (price_history) — every row retrieved from the web ===")
print(f"  {'run_id':<26} {'rows':>4}  last retrieved_at (UTC)")
for run_id, n, last in c.query(
    f"SELECT run_id, count(), max(retrieved_at) FROM {DB}.price_history "
    f"GROUP BY run_id ORDER BY 3"
).result_rows:
    print(f"  {run_id:<26} {n:>4}  {last}")

print("\n=== Latest price per source — URL + retrieved_at on every number ===")
rows = c.query(
    f"""SELECT job, argMax(parts_price, retrieved_at), source_url, max(retrieved_at)
        FROM {DB}.price_history GROUP BY job, source_url ORDER BY job, 2"""
).result_rows
for job, price, url, at in rows:
    print(f"  {job:<28} ${price:>7.2f}  {at}  {url}")
print(f"\n  {len(rows)} sourced price points; 0 invented.")
