# data/

Drop the Cowork CSVs here (day-zero seed for ClickHouse, loaded in Phase 1):

- `retail_parts.csv` — parts prices incl. the `source_url` column (PartsGeek product URLs)
- labor rates CSV (regional hourly rates + source URLs)
- labor hours CSV (per-job book-hour ranges + source URLs)

Exact filenames/headers are verified at load time — `data/seed_load.py` prints the real
headers before mapping anything.
