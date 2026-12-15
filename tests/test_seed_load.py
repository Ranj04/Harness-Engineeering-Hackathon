import importlib.util
from datetime import timezone
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "data" / "seed_load.py"
SPEC = importlib.util.spec_from_file_location("parts_oracle_seed_load", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
seed_load = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed_load)


def test_to_dt_returns_utc_aware_datetime():
    result = seed_load.to_dt(" 2025-06-03 ")

    assert result.tzinfo is timezone.utc
    assert result.utcoffset().total_seconds() == 0
    assert (result.year, result.month, result.day) == (2025, 6, 3)


def test_norm_or_log_rejects_unknown_job(capsys):
    assert seed_load.norm_or_log("Warp-drive tuneup", "test") is None
    assert "unrecognized job" in capsys.readouterr().out

