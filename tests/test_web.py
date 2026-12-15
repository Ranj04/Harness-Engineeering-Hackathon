from fastapi.testclient import TestClient

from web.main import app


client = TestClient(app)


def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True, "service": "parts-oracle"}


def test_verdict_without_payment_returns_402():
    response = client.post("/verdict", json={"quote_text": "offline quote"})

    assert response.status_code == 402
    assert response.json()["error"] == "payment required"


def test_verdict_with_bogus_payment_returns_402():
    response = client.post(
        "/verdict",
        headers={"X-Payment": "bogus"},
        json={"quote_text": "offline quote"},
    )

    assert response.status_code == 402
    assert response.json()["error"] == "payment required"
