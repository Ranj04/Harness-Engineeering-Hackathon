"""Senso cited.md publishing adapter.

Interface:
    publish_report(markdown, title, summary) -> {"url": ..., "mode": "senso" | "gist_fallback"}

Flow (mirrors the official CLI's HTTP calls, base https://apiv2.senso.ai/api/v1):
    1. find-or-create the report's geo question (publish requires geo_question_id)
    2. find existing published content for that question -> content_id, so each
       cycle UPDATES the living report instead of stacking new articles
    3. POST /org/content-engine/publish -> live cited.md external_url

On any Senso failure: fall back to a public GitHub Gist, honestly labeled
(mode="gist_fallback"). If that also fails, raise PublishError — the caller
logs and degrades; nothing here ever pretends to have published.
"""

import os

import requests
from dotenv import load_dotenv

load_dotenv()

BASE = "https://apiv2.senso.ai/api/v1"
REPORT_QUESTION = "What is a fair price for common 2018 Honda Civic repairs right now?"
TIMEOUT = 30


class PublishError(Exception):
    pass


def _headers() -> dict:
    key = os.getenv("SENSO_API_KEY")
    if not key:
        raise PublishError("SENSO_API_KEY not set")
    return {"X-API-Key": key, "Content-Type": "application/json"}


def _report_question_id() -> str:
    resp = requests.get(
        f"{BASE}/org/questions",
        headers=_headers(),
        params={"question_type": "organization"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    questions = data if isinstance(data, list) else data.get("questions", [])
    for q in questions:
        if q.get("question_text", q.get("text", "")).strip() == REPORT_QUESTION:
            return q["geo_question_id"]
    resp = requests.post(
        f"{BASE}/org/questions",
        headers=_headers(),
        json={"question_text": REPORT_QUESTION, "type": "decision", "tag_ids": []},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    q = resp.json()
    return q["geo_question_id"]


def _existing_content_id(question_id: str) -> str | None:
    resp = requests.get(
        f"{BASE}/org/content/verification",
        headers=_headers(),
        params={"status": "published"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    for item in resp.json().get("items", []):
        if item.get("geo_question_id") == question_id:
            return item.get("content_id")
    return None


def _extract_cited_url(payload) -> str | None:
    """Find a cited.md external_url anywhere in a publish/verification payload."""
    if isinstance(payload, dict):
        if payload.get("publisher_slug") == "cited-md" and payload.get("external_url"):
            return payload["external_url"]
        for v in payload.values():
            url = _extract_cited_url(v)
            if url:
                return url
    elif isinstance(payload, list):
        for v in payload:
            url = _extract_cited_url(v)
            if url:
                return url
    return None


def _publish_senso(markdown: str, title: str, summary: str) -> str:
    question_id = _report_question_id()
    body = {
        "geo_question_id": question_id,
        "raw_markdown": markdown,
        "seo_title": title,
        "summary": summary,
    }
    content_id = _existing_content_id(question_id)
    if content_id:
        body["content_id"] = content_id
    resp = requests.post(
        f"{BASE}/org/content-engine/publish", headers=_headers(), json=body, timeout=TIMEOUT
    )
    resp.raise_for_status()
    url = _extract_cited_url(resp.json())
    if not url:  # response shape defensive: fall back to the verification list
        verification = requests.get(
            f"{BASE}/org/content/verification",
            headers=_headers(),
            params={"status": "published"},
            timeout=TIMEOUT,
        )
        verification.raise_for_status()
        for item in verification.json().get("items", []):
            if item.get("geo_question_id") == question_id:
                url = _extract_cited_url(item)
                break
    if not url:
        raise PublishError("publish succeeded but no cited.md external_url found")
    return url


def _publish_gist(markdown: str, title: str) -> str:
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise PublishError("gist fallback unavailable: GITHUB_TOKEN not set")
    resp = requests.post(
        "https://api.github.com/gists",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={
            "description": f"{title} (FALLBACK publication — Senso/cited.md was unreachable)",
            "public": True,
            "files": {"parts-oracle-report.md": {"content": markdown}},
        },
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["html_url"]


def publish_report(markdown: str, title: str, summary: str) -> dict:
    try:
        return {"url": _publish_senso(markdown, title, summary), "mode": "senso"}
    except Exception as senso_exc:  # noqa: BLE001 — fall back, honestly labeled
        try:
            fallback_md = (
                "> **Note: this is a fallback publication (GitHub Gist).** "
                "The primary cited.md (Senso) publish failed this cycle.\n\n" + markdown
            )
            return {
                "url": _publish_gist(fallback_md, title),
                "mode": "gist_fallback",
                "senso_error": str(senso_exc)[:200],
            }
        except Exception as gist_exc:  # noqa: BLE001
            raise PublishError(
                f"senso failed ({str(senso_exc)[:150]}); gist failed ({str(gist_exc)[:150]})"
            ) from gist_exc
