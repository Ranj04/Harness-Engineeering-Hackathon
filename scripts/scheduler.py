"""Autonomy spine: trigger full_cycle on a schedule, unattended.

Runs against the Render Workflows local task server (RENDER_USE_LOCAL_DEV=true
-> localhost:8120), per the documented local dev path. On a deployed Render
Workflow this loop is replaced by a Render cron/schedule — the task code is
identical; only the trigger moves.

    RENDER_USE_LOCAL_DEV=true python scripts/scheduler.py --interval-min 10

The timestamped log lines this prints (plus the task server's own run log)
are the unattended-cycles evidence for the demo.
"""

import argparse
import functools
import time
from datetime import datetime, timezone

from render import Render

print = functools.partial(print, flush=True)  # unbuffered: the log IS the evidence


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval-min", type=float, default=10.0)
    parser.add_argument("--cycles", type=int, default=0, help="0 = run forever")
    args = parser.parse_args()

    render = Render()
    n = 0
    print(f"[{now()}] scheduler up: full_cycle every {args.interval_min} min, unattended")
    while True:
        n += 1
        print(f"[{now()}] scheduler: triggering cycle #{n}")
        try:
            run = render.workflows.run_task("full_cycle", [])
            # render 1.x returns TaskRunDetails; the task's return value is results[0]
            results = getattr(run, "results", None) or []
            result = results[0] if results else None
            published = (result or {}).get("published", {}) if isinstance(result, dict) else {}
            print(f"[{now()}] scheduler: cycle #{n} completed — "
                  f"report [{published.get('mode')}] {published.get('url')}")
        except Exception as exc:  # noqa: BLE001 — the agent degrades, never dies
            print(f"[{now()}] scheduler: cycle #{n} FAILED ({str(exc)[:200]}) — will retry next tick")
        if args.cycles and n >= args.cycles:
            print(f"[{now()}] scheduler: {n} cycles done, exiting")
            return
        time.sleep(args.interval_min * 60)


if __name__ == "__main__":
    main()
