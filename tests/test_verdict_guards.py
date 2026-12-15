"""Offline tests for /verdict abuse limits and error handling.

Every upstream (Anthropic, ClickHouse, Telegram) is replaced with a fake, so
nothing here can spend money or send a message.
"""

import pytest
from fastapi.testclient import TestClient

import web.main as main

BENCH = {
    "labor_rate": 100.0,
    "labor_rate_source_url": "https://example.test/rate",
    "jobs": {
        "Alternator": {
            "status": "ok",
            "labor_rate": 100.0,
            "labor_rate_source_url": "https://example.test/rate",
            "hours": {"low": 1.0, "high": 2.0, "source_url": "https://example.test/hours"},
            "parts_sources": [
                {"price": 200.0, "source_url": "https://example.test/p", "retrieved_at": "2026-06-12"}
            ],
            "fair_low": 300.0,
            "fair_high": 400.0,
        }
    },
}
ITEMS = [{"description": "Alternator", "job": "Alternator", "quoted_price": 350.0}]
PAID = {"X-Payment": "simulated-test"}


@pytest.fixture
def calls(monkeypatch):
    seen = {"extract": 0, "bench": 0, "telegram": 0}

    def fake_extract(text):
        seen["extract"] += 1
        return ITEMS

    def fake_bench(client):
        seen["bench"] += 1
        return BENCH

    def fake_telegram(text):
        seen["telegram"] += 1
        return {"sent": False, "reason": "test"}

    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("ALLOW_SIMULATED_PAYMENTS", raising=False)
    monkeypatch.setenv("PAYMENT_MODE", "simulated")
    monkeypatch.setattr(main, "extract_items", fake_extract)
    monkeypatch.setattr(main, "compute_benchmarks", fake_bench)
    monkeypatch.setattr(main, "get_client", lambda: object())
    monkeypatch.setattr(main, "send_telegram", fake_telegram)
    monkeypatch.setattr(main, "verdict_limiter", main.RateLimiter(per_client=2, global_limit=3))
    return seen


@pytest.fixture
def client():
    return TestClient(main.app)


def test_paid_verdict_happy_path(client, calls):
    r = client.post("/verdict", json={"quote_text": "Alternator $350"}, headers=PAID)
    assert r.status_code == 200
    body = r.json()
    assert body["receipt"]["mode"] == "simulated"
    assert body["verdict"]["items"][0]["status"] == "verified"
    assert calls == {"extract": 1, "bench": 1, "telegram": 1}


def test_oversized_quote_rejected_before_any_upstream_call(client, calls):
    r = client.post("/verdict", json={"quote_text": "x" * (main.MAX_QUOTE_CHARS + 1)}, headers=PAID)
    assert r.status_code == 422
    assert calls == {"extract": 0, "bench": 0, "telegram": 0}


@pytest.mark.parametrize("text", ["", "   \n\t "])
def test_empty_or_blank_quote_rejected(client, calls, text):
    r = client.post("/verdict", json={"quote_text": text}, headers=PAID)
    assert r.status_code == 422
    assert calls["extract"] == 0


def test_oversized_payment_header_rejected(client, calls):
    header = "simulated-" + "a" * main.MAX_PAYMENT_HEADER_CHARS
    r = client.post("/verdict", json={"quote_text": "Alternator $350"}, headers={"X-Payment": header})
    assert r.status_code == 400
    assert calls["extract"] == 0


def test_per_client_rate_limit(client, calls):
    for _ in range(2):
        assert client.post("/verdict", json={"quote_text": "q"}, headers=PAID).status_code == 200
    r = client.post("/verdict", json={"quote_text": "q"}, headers=PAID)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert calls == {"extract": 2, "bench": 2, "telegram": 2}


def test_unpaid_requests_do_not_use_rate_budget(client, calls):
    for _ in range(5):
        assert client.post("/verdict", json={"quote_text": "q"}).status_code == 402
    assert client.post("/verdict", json={"quote_text": "q"}, headers=PAID).status_code == 200


def test_global_rate_limit_across_clients():
    limiter = main.RateLimiter(per_client=10, global_limit=3)
    assert [limiter.allow(f"ip{i}")[0] for i in range(4)] == [True, True, True, False]


def test_simulated_payment_refused_on_render_by_default(client, calls, monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    r = client.post("/verdict", json={"quote_text": "q"}, headers=PAID)
    assert r.status_code == 402
    assert calls["extract"] == 0
    monkeypatch.setenv("ALLOW_SIMULATED_PAYMENTS", "true")
    assert client.post("/verdict", json={"quote_text": "q"}, headers=PAID).status_code == 200


def test_real_payment_mode_returns_501_not_500(client, calls, monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "real")
    monkeypatch.delenv("CDP_API_KEY_ID", raising=False)
    r = client.post("/verdict", json={"quote_text": "q"}, headers=PAID)
    assert r.status_code == 501
    assert r.json()["error"] == "payment unavailable"
    assert calls["extract"] == 0


def test_extraction_failure_returns_502(client, calls, monkeypatch):
    def boom(text):
        raise RuntimeError("anthropic down")

    monkeypatch.setattr(main, "extract_items", boom)
    r = client.post("/verdict", json={"quote_text": "not the sample"}, headers=PAID)
    assert r.status_code == 502
    assert calls["telegram"] == 0


def test_extraction_failure_on_sample_uses_labeled_cache(client, calls, monkeypatch):
    def boom(text):
        raise RuntimeError("anthropic down")

    monkeypatch.setattr(main, "extract_items", boom)
    sample = (main.DATA_DIR / "sample_quote.txt").read_text()
    r = client.post("/verdict", json={"quote_text": sample}, headers=PAID)
    assert r.status_code == 200
    assert r.json()["extraction_source"] == "cache_fallback"


def test_clickhouse_outage_returns_503(client, calls, monkeypatch):
    def down(c):
        raise ConnectionError("clickhouse down")

    monkeypatch.setattr(main, "compute_benchmarks", down)
    r = client.post("/verdict", json={"quote_text": "q"}, headers=PAID)
    assert r.status_code == 503
    assert calls["telegram"] == 0


def test_missing_labor_rate_returns_503(client, calls, monkeypatch):
    monkeypatch.setattr(main, "compute_benchmarks",
                        lambda c: {"error": "no_data: national labor rate missing", "jobs": {}})
    r = client.post("/verdict", json={"quote_text": "q"}, headers=PAID)
    assert r.status_code == 503
    assert calls["telegram"] == 0


def test_oversized_body_rejected_by_content_length(client, calls):
    body = b'{"quote_text": "' + b"x" * (main.MAX_BODY_BYTES + 1) + b'"}'
    r = client.post("/verdict", content=body, headers={**PAID, "Content-Type": "application/json"})
    assert r.status_code == 413
    assert calls["extract"] == 0


def test_oversized_streamed_body_rejected(client, calls):
    def chunks():
        yield b'{"quote_text": "'
        for _ in range(main.MAX_BODY_BYTES // 1024 + 2):
            yield b"x" * 1024
        yield b'"}'

    r = client.post("/verdict", content=chunks(), headers={**PAID, "Content-Type": "application/json"})
    assert r.status_code == 413
    assert calls["extract"] == 0
