import pytest

from shared.jobs import UNMAPPED
from web.main import _judge


def _benchmark_entry(status, fair_low=100.0, fair_high=200.0):
    return {
        "status": status,
        "fair_low": fair_low,
        "fair_high": fair_high,
        "labor_rate": 150.0,
        "labor_rate_source_url": "https://sources.example/labor-rate",
        "hours": {
            "low": 0.5,
            "high": 1.0,
            "source_url": "https://sources.example/hours",
        },
        "parts_sources": [],
    }


def test_judge_all_statuses_totals_and_counts():
    items = [
        {"description": "mystery work", "job": UNMAPPED, "quoted_price": 99},
        {"description": "missing benchmark", "job": "Missing", "quoted_price": 88},
        {"description": "empty benchmark", "job": "Empty", "quoted_price": 77},
        {"description": "service", "job": "Labor", "quoted_price": 120},
        {"description": "reasonable", "job": "Verified", "quoted_price": 250},
        {"description": "expensive", "job": "Flagged", "quoted_price": 300},
    ]
    bench = {
        "jobs": {
            "Empty": {"status": "no_data"},
            "Labor": _benchmark_entry("labor_only", 75, 150),
            "Verified": _benchmark_entry("ok", 200, 250),
            "Flagged": _benchmark_entry("ok", 100, 200),
        }
    }

    result = _judge(items, bench)

    assert [item["status"] for item in result["items"]] == [
        "unmapped",
        "no_data",
        "no_data",
        "inspection",
        "verified",
        "flagged",
    ]
    assert result["items"][-1]["pct_over_fair_high"] == 50.0
    assert result["items"][-2]["quoted_price"] == result["items"][-2]["fair_high"]
    assert result["status_counts"] == {
        "unmapped": 1,
        "no_data": 2,
        "inspection": 1,
        "verified": 1,
        "flagged": 1,
    }
    assert result["judged_quoted_total"] == pytest.approx(670.0)
    assert result["fair_total_low"] == pytest.approx(375.0)
    assert result["fair_total_high"] == pytest.approx(600.0)

