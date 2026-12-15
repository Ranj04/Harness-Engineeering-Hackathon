import pytest

from shared.jobs import CANONICAL_JOBS, PRODUCT_URLS, UNMAPPED, normalize_job


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Alternator", "Alternator"),
        ("  alternator  ", "Alternator"),
        ("FRONT BRAKE PADS (PER AXLE)", "Front brake pads (per axle)"),
        ("alternators", UNMAPPED),
        ("", UNMAPPED),
    ],
)
def test_normalize_job(raw, expected):
    assert normalize_job(raw) == expected


def test_product_urls_only_use_canonical_jobs():
    assert set(PRODUCT_URLS) <= set(CANONICAL_JOBS)


def test_canonical_job_inventory():
    assert len(CANONICAL_JOBS) == 17
    assert len(set(CANONICAL_JOBS)) == 17
    assert UNMAPPED not in CANONICAL_JOBS

