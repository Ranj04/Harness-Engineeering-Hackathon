"""Phase 0 verify gate: ping every platform credential in .env.

Prints PASS / FAIL / SKIP per service and the active payment mode.
Never crashes — a dead service is a finding, not an error.
"""

import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

RESULTS: list[tuple[str, str, str]] = []  # (service, status, detail)


def record(service: str, status: str, detail: str = "") -> None:
    RESULTS.append((service, status, detail))


def check_clickhouse() -> None:
    host = os.getenv("CH_HOST")
    if not host:
        record("ClickHouse", "SKIP", "CH_HOST not set")
        return
    try:
        import clickhouse_connect

        client = clickhouse_connect.get_client(
            host=host,
            port=int(os.getenv("CH_PORT", "8443")),
            username=os.getenv("CH_USER", "default"),
            password=os.getenv("CH_PASSWORD", ""),
            secure=True,
        )
        value = client.query("SELECT 1").result_rows[0][0]
        record("ClickHouse", "PASS" if value == 1 else "FAIL", f"SELECT 1 -> {value}")
    except Exception as exc:  # noqa: BLE001
        record("ClickHouse", "FAIL", str(exc)[:120])


def check_anthropic() -> None:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        record("Anthropic", "SKIP", "ANTHROPIC_API_KEY not set")
        return
    try:
        resp = requests.get(
            "https://api.anthropic.com/v1/models",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            timeout=15,
        )
        if resp.ok:
            count = len(resp.json().get("data", []))
            record("Anthropic", "PASS", f"{count} models visible")
        else:
            record("Anthropic", "FAIL", f"HTTP {resp.status_code}: {resp.text[:80]}")
    except Exception as exc:  # noqa: BLE001
        record("Anthropic", "FAIL", str(exc)[:120])


def check_senso() -> None:
    key = os.getenv("SENSO_API_KEY")
    if not key:
        record("Senso", "SKIP", "SENSO_API_KEY not set")
        return
    try:
        # Auth check against the same API base the official CLI uses.
        resp = requests.get(
            "https://apiv2.senso.ai/api/v1/org/me",
            headers={"X-API-Key": key},
            timeout=15,
        )
        if resp.status_code in (401, 403):
            record("Senso", "FAIL", f"auth rejected (HTTP {resp.status_code})")
        elif resp.ok:
            org = resp.json().get("name", "?")
            record("Senso", "PASS", f"key accepted (org: {org})")
        else:
            record("Senso", "WARN", f"HTTP {resp.status_code} (key not rejected; endpoint shape may differ)")
    except Exception as exc:  # noqa: BLE001
        record("Senso", "FAIL", str(exc)[:120])


def check_composio() -> None:
    key = os.getenv("COMPOSIO_API_KEY")
    if not key:
        record("Composio", "SKIP", "COMPOSIO_API_KEY not set")
        return
    try:
        resp = requests.get(
            "https://backend.composio.dev/api/v3/toolkits?limit=1",
            headers={"x-api-key": key},
            timeout=15,
        )
        if resp.status_code in (401, 403):
            record("Composio", "FAIL", f"auth rejected (HTTP {resp.status_code})")
        elif resp.ok:
            record("Composio", "PASS", "key accepted")
        else:
            record("Composio", "WARN", f"HTTP {resp.status_code} (key not rejected; endpoint shape may differ)")
    except Exception as exc:  # noqa: BLE001
        record("Composio", "FAIL", str(exc)[:120])


def check_render() -> None:
    key = os.getenv("RENDER_API_KEY")
    if not key:
        record("Render", "SKIP", "RENDER_API_KEY not set (only needed for API-driven deploys)")
        return
    try:
        resp = requests.get(
            "https://api.render.com/v1/services",
            headers={"Authorization": f"Bearer {key}"},
            timeout=15,
        )
        if resp.ok:
            record("Render", "PASS", f"{len(resp.json())} services visible")
        else:
            record("Render", "FAIL", f"HTTP {resp.status_code}")
    except Exception as exc:  # noqa: BLE001
        record("Render", "FAIL", str(exc)[:120])


def main() -> int:
    check_clickhouse()
    check_anthropic()
    check_senso()
    check_composio()
    check_render()

    mode = os.getenv("PAYMENT_MODE", "simulated")
    print("\n=== Parts Oracle — Phase 0 smoke ===")
    for service, status, detail in RESULTS:
        print(f"  [{status:<4}] {service:<11} {detail}")
    print(f"\n  Payment mode: {mode}" + ("  (labeled simulated receipts)" if mode == "simulated" else ""))

    hard_fail = any(s == "FAIL" for _, s, _ in RESULTS)
    print("\n  Gate:", "FAIL — fix the above before 'go'" if hard_fail else "PASS (SKIPs are unfilled keys)")
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
