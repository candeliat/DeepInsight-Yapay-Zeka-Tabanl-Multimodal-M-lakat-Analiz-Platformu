"""Pure deployment checks: no credentials, network or model calls."""
import pytest

from app.core.deployment import deployment_policy


def test_api_origin_enforced_on_actual_request_even_if_proxy_answers_preflight():
    from fastapi.testclient import TestClient
    from app.main import app, allowed_origins
    client = TestClient(app)
    denied = client.get("/api/v1/users/me", headers={"Origin": "https://untrusted.example"})
    assert denied.status_code == 403
    assert denied.json()["detail"] == "Browser origin is not allowed."
    assert client.get("/api/v1/users/me", headers={"Origin": allowed_origins[0]}).status_code == 401
    assert client.get("/api/v1/users/me").status_code == 401


def test_development_explicit_origins_and_docs():
    assert deployment_policy("development", "http://localhost:3000", "") == (
        ["http://localhost:3000"], True,
    )


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_hosted_environment_disables_docs(environment):
    assert deployment_policy(environment, "https://app.example.com", "https://app.example.com/reset-password") == (
        ["https://app.example.com"], False,
    )


@pytest.mark.parametrize("origin", ["*", "https://*.example.com", "", "https://app.example.com/path", "https://user:pass@app.example.com", "https://app.example.com?x=1"])
def test_invalid_origins_rejected(origin):
    with pytest.raises(ValueError):
        deployment_policy("development", origin, "")


@pytest.mark.parametrize("environment,origin,redirect", [
    ("prod", "https://app.example.com", "https://app.example.com/reset-password"),
    ("production", "http://localhost:3000", "https://app.example.com/reset-password"),
    ("production", "https://app.example.com", "http://localhost:3000/reset-password"),
    ("staging", "https://dev.example.com", "https://app.example.com/reset-password"),
])
def test_unsafe_hosted_configuration_rejected(environment, origin, redirect):
    with pytest.raises(ValueError):
        deployment_policy(environment, origin, redirect)
