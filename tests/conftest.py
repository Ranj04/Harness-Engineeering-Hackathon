import os

import pytest


@pytest.fixture(autouse=True)
def offline_environment(monkeypatch):
    """Remove live-service credentials and force the simulated payment path."""
    names = {
        "ANTHROPIC_API_KEY",
        "COMPOSIO_API_KEY",
        "COMPOSIO_TELEGRAM_CHAT_ID",
        "COMPOSIO_USER_ID",
        "SENSO_API_KEY",
        "GITHUB_TOKEN",
        "RENDER",
        "ALLOW_SIMULATED_PAYMENTS",
    }
    names.update(name for name in os.environ if name.startswith("CH_"))
    for name in names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PAYMENT_MODE", "simulated")

