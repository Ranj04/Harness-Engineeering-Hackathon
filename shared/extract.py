"""Quote extraction via Claude — enum-locked, never invents.

INTEGRITY: the model only classifies text the customer pasted. It never
produces a price that enters a verdict — quoted_price is transcribed from the
quote; all fair-range numbers come from ClickHouse rows. The schema's job enum
is exactly shared.jobs.CANONICAL_JOBS + "unmapped"; structured output makes
anything else unrepresentable.
"""

import json
import os

import anthropic
from dotenv import load_dotenv

from shared.jobs import CANONICAL_JOBS, UNMAPPED

load_dotenv()

MODEL = "claude-sonnet-4-6"

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {
                        "type": "string",
                        "description": "The line item text as written in the quote",
                    },
                    "job": {
                        "type": "string",
                        "enum": CANONICAL_JOBS + [UNMAPPED],
                    },
                    "quoted_price": {
                        "type": "number",
                        "description": "The price exactly as quoted for this line",
                    },
                },
                "required": ["description", "job", "quoted_price"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

SYSTEM = """You extract repair line items from auto-shop quotes.

Rules (violating any of these is a critical failure):
- Extract ONLY line items that appear in the quote text. NEVER invent, infer,
  or add items that are not written there.
- EXCLUDE total, subtotal, tax, and grand-total lines entirely.
- Map each item to the canonical job enum only when it clearly matches;
  otherwise use "unmapped". Never force a fit.
- quoted_price is the price exactly as written for that line. Never estimate
  or adjust prices.
"""


def extract_items(quote_text: str) -> list[dict]:
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    response = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": f"Extract the line items from this quote:\n\n{quote_text}"}],
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
    )
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)["items"]
