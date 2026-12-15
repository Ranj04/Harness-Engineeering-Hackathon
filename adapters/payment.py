"""Payment adapter — x402-style gate for the verdict endpoint.

Interface:
    check_payment(payment_header) -> {"paid": bool, "receipt": ... | "instructions": ...}

PAYMENT_MODE=simulated (default): mimics the x402 flow shape — unpaid requests
get 402 instructions, a retry with the X-Payment header gets a receipt that is
ALWAYS labeled {"mode": "simulated"}. Never presented as a real payment.

Simulated payments cost the caller nothing, so they are refused when the app
runs on Render (the RENDER env var is set there) unless the operator opts in
with ALLOW_SIMULATED_PAYMENTS=true. Locally they stay on, so the demo works.

PAYMENT_MODE=real: requires CDP/x402 credentials; not implemented until the
event provides them — fails loudly rather than pretending.
"""

import os
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

PRICE_USD = "0.05"
NETWORK = "base-sepolia"


def mode() -> str:
    return os.getenv("PAYMENT_MODE", "simulated")


def simulated_allowed() -> bool:
    flag = os.getenv("ALLOW_SIMULATED_PAYMENTS", "").strip().lower()
    if flag:
        return flag in ("1", "true", "yes")
    return not os.getenv("RENDER")  # fail closed when deployed on Render


def check_payment(payment_header: str | None) -> dict:
    if mode() == "real":
        if not (os.getenv("CDP_API_KEY_ID") and os.getenv("CDP_API_KEY_SECRET")):
            raise RuntimeError(
                "PAYMENT_MODE=real but CDP credentials are missing — refusing to fake it. "
                "Set PAYMENT_MODE=simulated or provide CDP_API_KEY_ID/CDP_API_KEY_SECRET."
            )
        raise NotImplementedError(
            "Real x402 settlement not implemented (no CDP test credentials at the event). "
            "The adapter boundary is here; swap in the x402 SDK without touching web/main.py."
        )

    if not simulated_allowed():
        return {
            "paid": False,
            "instructions": {
                "scheme": "x402-simulated",
                "price_usd": PRICE_USD,
                "network": NETWORK,
                "mode": "simulated",
                "how": "Simulated payments are disabled on this deployment "
                       "(set ALLOW_SIMULATED_PAYMENTS=true to enable them).",
            },
        }

    if payment_header and payment_header.startswith("simulated-"):
        return {
            "paid": True,
            "receipt": {
                "mode": "simulated",
                "amount_usd": PRICE_USD,
                "tx_id": f"sim-{uuid.uuid4().hex[:16]}",
                "payment_nonce": payment_header,
                "settled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "note": "SIMULATED payment — no real funds moved. Labeled per integrity rule.",
            },
        }

    return {
        "paid": False,
        "instructions": {
            "scheme": "x402-simulated",
            "price_usd": PRICE_USD,
            "network": NETWORK,
            "pay_to": os.getenv("X402_WALLET_ADDRESS") or "sim-wallet-parts-oracle",
            "how": "Retry the same request with header X-Payment: simulated-<any-nonce>",
            "mode": "simulated",
        },
    }
