import pytest

from adapters.payment import check_payment


def test_no_header_returns_simulated_instructions():
    result = check_payment(None)

    assert result["paid"] is False
    assert result["instructions"]["mode"] == "simulated"


def test_simulated_header_returns_simulated_receipt():
    result = check_payment("simulated-abc")

    assert result["paid"] is True
    assert result["receipt"]["mode"] == "simulated"
    assert result["receipt"]["payment_nonce"] == "simulated-abc"


def test_non_simulated_header_is_not_paid():
    result = check_payment("bogus")

    assert result["paid"] is False


def test_real_mode_without_cdp_credentials_raises(monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "real")
    monkeypatch.delenv("CDP_API_KEY_ID", raising=False)
    monkeypatch.delenv("CDP_API_KEY_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="CDP credentials are missing"):
        check_payment(None)


def test_real_mode_with_cdp_credentials_is_not_implemented(monkeypatch):
    monkeypatch.setenv("PAYMENT_MODE", "real")
    monkeypatch.setenv("CDP_API_KEY_ID", "offline-test-id")
    monkeypatch.setenv("CDP_API_KEY_SECRET", "offline-test-secret")

    with pytest.raises(NotImplementedError, match="Real x402 settlement not implemented"):
        check_payment(None)

