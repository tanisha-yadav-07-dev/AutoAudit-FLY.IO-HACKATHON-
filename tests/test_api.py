from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_liveness_endpoint() -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_audit_execution_is_not_falsely_enabled() -> None:
    response = client.post("/v1/audits")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "AUDIT_ENGINE_NOT_READY"


def test_request_body_limit_is_enforced() -> None:
    response = client.post(
        "/v1/targets/validate",
        content=b"x" * 20_000,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
