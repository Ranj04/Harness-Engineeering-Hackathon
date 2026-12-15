"""Composio notify adapter — Telegram ping on verdicts/publishes.

Interface:
    send_telegram(text) -> {"sent": bool, ...}

Degrades, never raises: a missing chat id or Composio error returns
{"sent": False, "reason": ...} and the caller's request continues.
Connected account user_id is the Composio entity that owns the Telegram bot;
it comes from COMPOSIO_USER_ID (never hard-coded).
"""

import os

import requests
from dotenv import load_dotenv

load_dotenv()

EXECUTE_URL = "https://backend.composio.dev/api/v3/tools/execute/TELEGRAM_SEND_MESSAGE"


def send_telegram(text: str) -> dict:
    api_key = os.getenv("COMPOSIO_API_KEY")
    chat_id = os.getenv("COMPOSIO_TELEGRAM_CHAT_ID")
    if not api_key:
        return {"sent": False, "reason": "COMPOSIO_API_KEY not set"}
    if not chat_id:
        return {"sent": False, "reason": "COMPOSIO_TELEGRAM_CHAT_ID not set"}
    user_id = os.getenv("COMPOSIO_USER_ID")  # Composio connected-account owner
    if not user_id:
        return {"sent": False, "reason": "COMPOSIO_USER_ID not set"}
    try:
        resp = requests.post(
            EXECUTE_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json={"user_id": user_id, "arguments": {"chat_id": chat_id, "text": text}},
            timeout=20,
        )
        body = resp.json()
        if resp.ok and body.get("successful"):
            return {"sent": True}
        return {"sent": False, "reason": str(body.get("error") or body)[:200]}
    except Exception as exc:  # noqa: BLE001 — notify must never kill a request
        return {"sent": False, "reason": str(exc)[:200]}
