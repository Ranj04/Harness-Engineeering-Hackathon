import asyncio
import json

from adapters import senso
from shared.jobs import PRODUCT_URLS
from workflow import tasks


def _json_ld(payload):
    return '<script type="application/ld+json">' + json.dumps(payload) + "</script>"


def test_parse_price_from_product_offer_dict():
    html = _json_ld({"@type": "Product", "offers": {"price": "42.50"}})
    assert tasks._parse_price(html) == 42.5


def test_parse_price_from_product_offer_list():
    html = _json_ld({"@type": "Product", "offers": [{"price": "19.99"}]})
    assert tasks._parse_price(html) == 19.99


def test_parse_price_uses_regex_fallback():
    assert tasks._parse_price('<div data-product=1>"price": "8.75"</div>') == 8.75


def test_parse_price_returns_none_for_unparseable_html():
    assert tasks._parse_price("<html>price unavailable</html>") is None


def _benchmarks():
    return {
        "labor_rate": 150.0,
        "labor_rate_source_url": "https://sources.example/rate",
        "jobs": {
            "Brake job": {
                "status": "ok",
                "fair_low": 250.0,
                "fair_high": 350.0,
                "parts_low": 100.0,
                "parts_high": 125.0,
                "parts_sources": [
                    {
                        "price": 100.0,
                        "source_url": "https://sources.example/part",
                        "retrieved_at": "2026-01-02 03:04:05",
                    }
                ],
                "hours": {
                    "low": 1.0,
                    "high": 1.5,
                    "source_url": "https://sources.example/brake-hours",
                },
                "drift_pct_since_prev_run": 5.0,
            },
            "Alignment": {
                "status": "labor_only",
                "fair_low": 150.0,
                "fair_high": 225.0,
                "parts_sources": [],
                "hours": {
                    "low": 1.0,
                    "high": 1.5,
                    "source_url": "https://sources.example/alignment-hours",
                },
            },
            "Unknown": {
                "status": "no_data",
                "parts_sources": [],
                "hours": None,
            },
        },
    }


def test_render_report_covers_ok_labor_only_no_data_and_drift():
    report = tasks._render_report(_benchmarks())

    assert "## Brake job" in report
    assert "**Fair range: $250.00–$350.00**" in report
    assert "Parts price drift: +5.0% since the previous cycle." in report
    assert "## Alignment" in report
    assert "**Fair labor range: $150.00–$225.00**" in report
    assert "## Unknown" in report
    assert "`no_data`" in report


class FakeCtx:
    async def run(self, task, *args):
        return await task.func(self, *args)


class FakeClient:
    def __init__(self):
        self.inserts = []

    def insert(self, table, rows, column_names):
        self.inserts.append((table, rows, column_names))


def test_full_cycle_runs_offline_with_fake_context(monkeypatch):
    client = FakeClient()
    benchmark = _benchmarks()
    published = {"url": "https://reports.example/offline", "mode": "test"}

    monkeypatch.setattr(tasks, "_fetch_price", lambda url: 12.34)
    monkeypatch.setattr(tasks, "get_client", lambda: client)
    monkeypatch.setattr(tasks, "compute_from_db", lambda db_client: benchmark)
    monkeypatch.setattr(tasks, "FETCH_SPACING_S", 0)
    monkeypatch.setattr(
        senso,
        "publish_report",
        lambda markdown, title, summary: published,
    )

    result = asyncio.run(tasks.full_cycle.func(FakeCtx()))

    expected_urls = sum(len(urls) for urls in PRODUCT_URLS.values())
    assert set(result) == {
        "started",
        "finished",
        "monitored",
        "published",
        "benchmark_jobs_ok",
    }
    assert result["monitored"] == {
        "run_id": result["monitored"]["run_id"],
        "jobs": len(PRODUCT_URLS),
        "fetched": expected_urls,
        "failed": 0,
    }
    assert result["monitored"]["run_id"].startswith("run-")
    assert result["published"] == published
    assert result["benchmark_jobs_ok"] == 1
    assert len(client.inserts) == 2 * len(PRODUCT_URLS)



def test_full_cycle_skips_publish_when_labor_rate_missing(monkeypatch):
    client = FakeClient()
    missing = {"error": "no_data: national labor rate missing", "jobs": {}}

    def fail_publish(*args):
        raise AssertionError("publish must not run without benchmarks")

    monkeypatch.setattr(tasks, "_fetch_price", lambda url: None)
    monkeypatch.setattr(tasks, "get_client", lambda: client)
    monkeypatch.setattr(tasks, "compute_from_db", lambda db_client: missing)
    monkeypatch.setattr(tasks, "FETCH_SPACING_S", 0)
    monkeypatch.setattr(senso, "publish_report", fail_publish)

    result = asyncio.run(tasks.full_cycle.func(FakeCtx()))

    assert result["published"]["mode"] == "skipped"
    assert result["published"]["url"] is None
    assert result["benchmark_jobs_ok"] == 0
