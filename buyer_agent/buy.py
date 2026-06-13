"""The demo buyer agent: asks for a verdict, hits the 402 paywall, pays, prints.

Standalone on purpose — this is another agent paying ours. Usage:
    python buyer_agent/buy.py [path-to-quote.txt]
"""

import json
import sys
import uuid
from pathlib import Path

import requests

ORACLE_URL = "http://localhost:8000/verdict"
DEFAULT_QUOTE = Path(__file__).resolve().parent.parent / "data" / "sample_quote.txt"


def main() -> int:
    quote_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_QUOTE
    quote_text = quote_path.read_text()
    print(f"[buyer] asking the oracle about {quote_path.name} "
          f"(quote total on paper: see TOTAL line)")

    r = requests.post(ORACLE_URL, json={"quote_text": quote_text}, timeout=120)
    if r.status_code != 402:
        print(f"[buyer] expected 402 paywall, got HTTP {r.status_code} — aborting")
        return 1
    pay = r.json()["payment"]
    print(f"[buyer] HTTP 402 — oracle wants ${pay['price_usd']} ({pay['scheme']}, mode={pay['mode']})")

    nonce = f"simulated-{uuid.uuid4().hex[:12]}"
    print(f"[buyer] paying: X-Payment: {nonce}")
    r = requests.post(
        ORACLE_URL,
        json={"quote_text": quote_text},
        headers={"X-Payment": nonce},
        timeout=180,
    )
    if not r.ok:
        print(f"[buyer] payment retry failed: HTTP {r.status_code}: {r.text[:300]}")
        return 1
    data = r.json()

    print(f"\n[buyer] receipt: {json.dumps(data['receipt'])}")
    print(f"[buyer] {data['summary']}\n")
    print("[buyer] cited verdict:")
    for item in data["verdict"]["items"]:
        line = f"  [{item['status'].upper():<10}] {item['description']}: ${item['quoted_price']:.2f}"
        if "fair_low" in item:
            line += f" (fair ${item['fair_low']:.2f}-{item['fair_high']:.2f})"
        if "pct_over_fair_high" in item:
            line += f" — {item['pct_over_fair_high']:+.1f}% over fair high"
        print(line)
        for src in (item.get("provenance") or {}).get("parts_sources", []):
            print(f"               ${src['price']:.2f} <- {src['source_url']} @ {src['retrieved_at']}")
    print(f"\n[buyer] telegram notify: {data['notified']}")
    print(f"[buyer] full JSON saved to /tmp/verdict.json")
    Path("/tmp/verdict.json").write_text(json.dumps(data, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
