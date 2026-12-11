"""Adres/hesap başına istek sınırları, gövde boyutu ve yüklemede erken oturum doğrulaması."""
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.core import rate_limit, request_guard
from app.core.rate_limit import SlidingWindowLimiter, client_address
from app.main import app, allowed_origins

REAL_VERIFY = request_guard.verify_upload_token
LOGIN = "/api/v1/auth/login"
VIDEO = "/api/v1/analytics/analyze/6f1c2b34-0000-4000-8000-000000000001"


def _scope(*forwarded, client="10.0.0.5"):
    return {"headers": [(b"x-forwarded-for", f.encode()) for f in forwarded], "client": (client, 1)}


@pytest.mark.parametrize("scope, expected", [
    (_scope("8.8.8.8"), "8.8.8.8"),
    (_scope("1.1.1.1, 8.8.8.8, 10.1.2.3"), "8.8.8.8"),  # solu istemci uydurabilir, sağdaki iç vekil atlanır
    (_scope("1.1.1.1", "8.8.8.8"), "8.8.8.8"),
    (_scope("bozuk, 10.0.0.1"), "10.0.0.5"),
    (_scope(), "10.0.0.5"),
    (_scope("2a00:1450:4017:80c::200e"), "2a00:1450:4017:80c::/64"),
])
def test_client_address_cannot_be_spoofed(scope, expected):
    assert client_address(scope) == expected


def test_idle_keys_are_forgotten():
    now = [0.0]
    limiter = SlidingWindowLimiter([(5, 60.0)], clock=lambda: now[0])
    for i in range(1000):
        limiter.hit(f"rastgele-{i}")
    now[0] = 200.0
    limiter.hit("yeni")
    assert list(limiter._hits) == ["yeni"]


@pytest.fixture
def supabase_login(monkeypatch):
    client = MagicMock()
    client.auth.sign_in_with_password.side_effect = RuntimeError("Invalid login credentials")
    monkeypatch.setattr("supabase.create_client", lambda *a, **k: client)
    monkeypatch.setattr("app.api.routes.auth.supabase", MagicMock())
    return client.auth.sign_in_with_password


def _login(email="a@example.com", ip="8.8.8.8"):
    return TestClient(app).post(LOGIN, json={"email": email, "password": "deneme-1234"}, headers={"X-Forwarded-For": ip})


def test_password_guessing_is_stopped_without_locking_others(supabase_login, monkeypatch):
    monkeypatch.setattr(rate_limit, "_pair_limiters", {"login": SlidingWindowLimiter([(3, 300.0)])})
    assert [_login().status_code for _ in range(3)] == [401] * 3
    blocked = _login("A@Example.com")  # büyük harf sınırı atlatmaz
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
    assert supabase_login.call_count == 3  # engellenen deneme Supabase'e gitmez
    assert _login("b@example.com").status_code == 401  # aynı ağdaki başka kullanıcı
    assert _login(ip="9.9.9.9").status_code == 401  # hesap sahibi kendi ağından


def test_distributed_guessing_hits_the_account_limit(supabase_login, monkeypatch):
    monkeypatch.setattr(rate_limit, "_account_limiters", {"login": SlidingWindowLimiter([(3, 3600.0)])})
    assert [_login(ip=f"8.8.8.{i}").status_code for i in range(1, 5)] == [401, 401, 401, 429]


@pytest.mark.parametrize("path, action", [
    ("login", "login"), ("register", "register"), ("forgot-password", "forgot"), ("reset-password", "reset"), ("refresh", "refresh"),
])
def test_every_public_auth_endpoint_is_limited(path, action, monkeypatch):
    limiter = SlidingWindowLimiter([(1, 60.0)])
    limiter.hit("8.8.8.8")
    monkeypatch.setattr(rate_limit, "_address_limiters", {action: limiter})
    body = {"email": "a@example.com", "password": "Deneme-1234", "new_password": "Deneme-1234", "refresh_token": "r" * 20,
            "privacy_accepted": True}
    if path == "reset-password":
        body["token_hash"] = "h" * 56
    assert TestClient(app).post(f"/api/v1/auth/{path}", json=body, headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 429


def test_general_limit_is_readable_by_the_browser(monkeypatch):
    limiter = SlidingWindowLimiter([(1, 60.0)])
    monkeypatch.setattr(rate_limit, "_address_limiters", {"api": limiter})
    origin = {"Origin": allowed_origins[0]}
    c = TestClient(app)
    assert c.get("/api/v1/cv", headers=origin).status_code == 401
    blocked = c.get("/api/v1/cv", headers=origin)
    assert blocked.status_code == 429
    assert blocked.headers["access-control-allow-origin"] == allowed_origins[0]
    assert "çok fazla istek" in blocked.json()["detail"]


def test_security_headers_on_api_responses():
    for path in ("/api/v1/cv", "/"):
        headers = TestClient(app).get(path).headers
        assert headers["x-content-type-options"] == "nosniff" and headers["cache-control"] == "no-store"
        assert headers["cross-origin-resource-policy"] == "same-origin"


def test_anonymous_upload_is_rejected_before_the_body_is_read(monkeypatch):
    import starlette.formparsers as parsers
    monkeypatch.setattr(request_guard, "verify_upload_token", REAL_VERIFY)
    read = MagicMock()
    monkeypatch.setattr(parsers.MultiPartParser, "on_part_data", read)
    resp = TestClient(app).post(VIDEO, files={"file": ("a.webm", b"x" * 1024, "video/webm")})
    assert resp.status_code == 401
    read.assert_not_called()


def test_declared_oversized_body_is_rejected():
    assert TestClient(app).post(LOGIN, content=b"x" * (request_guard.MAX_JSON_BYTES + 1)).status_code == 413


@pytest.mark.parametrize("content_type", ["application/json", "multipart/form-data; boundary=b"])
def test_chunked_body_is_cut_at_the_limit(content_type, monkeypatch):
    monkeypatch.setattr(request_guard, "body_limit", lambda path, is_upload: 1024 * 1024)
    sent = []

    def chunks():
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.webm"\r\n\r\n'
        for i in range(50):
            sent.append(i)
            yield b"x" * 100_000

    path = LOGIN if "json" in content_type else VIDEO
    assert TestClient(app).post(path, content=chunks(), headers={"Content-Type": content_type}).status_code == 413


def test_video_may_be_larger_than_other_uploads():
    assert request_guard.body_limit(VIDEO, True) > request_guard.body_limit("/api/v1/cv/upload", True) > request_guard.body_limit(LOGIN, False)
