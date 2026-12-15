import pytest

from adapters import notify


@pytest.mark.parametrize(
    ("api_key", "chat_id", "reason"),
    [
        (None, None, "COMPOSIO_API_KEY not set"),
        ("offline-key", None, "COMPOSIO_TELEGRAM_CHAT_ID not set"),
    ],
)
def test_send_telegram_returns_unsent_when_configuration_is_missing(
    monkeypatch, api_key, chat_id, reason
):
    if api_key:
        monkeypatch.setenv("COMPOSIO_API_KEY", api_key)
    if chat_id:
        monkeypatch.setenv("COMPOSIO_TELEGRAM_CHAT_ID", chat_id)

    def fail_if_called(*args, **kwargs):
        raise AssertionError("requests.post must not run without configuration")

    monkeypatch.setattr(notify.requests, "post", fail_if_called)

    assert notify.send_telegram("hello") == {"sent": False, "reason": reason}


def test_send_telegram_degrades_when_request_raises(monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "offline-key")
    monkeypatch.setenv("COMPOSIO_TELEGRAM_CHAT_ID", "offline-chat")

    def raise_offline(*args, **kwargs):
        raise OSError("network disabled for test")

    monkeypatch.setattr(notify.requests, "post", raise_offline)

    result = notify.send_telegram("hello")
    assert result["sent"] is False
    assert "network disabled for test" in result["reason"]

