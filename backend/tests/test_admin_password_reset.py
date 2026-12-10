"""Yöneticinin ürettiği tek kullanımlık şifre sıfırlama bağlantısı. Gerçek Supabase çağrısı yapılmaz."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from supabase_auth.errors import AuthApiError

from app.api.dependencies.auth import get_current_user, oauth2_scheme
from app.api.routes import auth as auth_route
from app.api.schemas.user import UserProfile
from app.main import app
from app.services import admin_service, organization_service, password_breach

LINK = "/api/v1/admin/password-reset-link"
RESET = "/api/v1/auth/reset-password"
HASH = "h" * 56


@pytest.fixture
def db(monkeypatch):
    fake = MagicMock()
    monkeypatch.setattr(admin_service, "supabase", fake)
    monkeypatch.setattr(auth_route, "supabase", fake)
    return fake


@pytest.fixture
def audit(monkeypatch):
    mock = AsyncMock()
    monkeypatch.setattr(organization_service, "log_audit", mock)
    return mock


@pytest.fixture
def admin():
    user = UserProfile(id="root", email="r@example.com", created_at="2026-01-01T00:00:00Z", user_metadata={}, app_metadata={"role": "admin"})
    app.dependency_overrides[oauth2_scheme] = lambda: "t"
    app.dependency_overrides[get_current_user] = lambda: user
    yield TestClient(app)
    app.dependency_overrides.clear()


def _generated(role=None):
    return SimpleNamespace(user=SimpleNamespace(id="u1", app_metadata={"role": role} if role else {}),
                           properties=SimpleNamespace(hashed_token=HASH))


def test_link_carries_code_in_fragment_and_is_audited(admin, db, audit):
    db.auth.admin.generate_link.return_value = _generated()
    link = admin.post(LINK, json={"email": "aday@example.com"}).json()["link"]
    page, fragment = link.split("#")
    assert page.endswith("/reset-password") and fragment == f"token_hash={HASH}&type=recovery"
    assert audit.await_args.args == ("root", None, "admin.password_reset_link", "user", "u1")
    assert HASH not in str(audit.await_args)


def test_no_link_for_admin_accounts(admin, db, audit):
    db.auth.admin.generate_link.return_value = _generated("admin")
    resp = admin.post(LINK, json={"email": "baska-yonetici@example.com"})
    assert resp.status_code == 403 and HASH not in resp.text
    audit.assert_not_awaited()


def test_unknown_email_and_service_failure(admin, db, audit):
    db.auth.admin.generate_link.side_effect = AuthApiError("User not found", 404, "user_not_found")
    assert admin.post(LINK, json={"email": "yok@example.com"}).status_code == 404
    db.auth.admin.generate_link.side_effect = RuntimeError("down")
    assert admin.post(LINK, json={"email": "a@example.com"}).status_code == 503


@pytest.fixture
def redeem(monkeypatch):
    temp = MagicMock()
    temp.auth.verify_otp.return_value = SimpleNamespace(user=SimpleNamespace(id="u1"))
    monkeypatch.setattr("supabase.create_client", lambda *a, **k: temp)
    monkeypatch.setattr(password_breach, "is_breached", AsyncMock(return_value=False))
    return temp.auth.verify_otp


def test_code_sets_new_password(db, redeem):
    resp = TestClient(app).post(RESET, json={"token_hash": HASH, "new_password": "Yeni-sifre-1"})
    assert resp.status_code == 200
    redeem.assert_called_once_with({"token_hash": HASH, "type": "recovery"})
    db.auth.admin.update_user_by_id.assert_called_once_with("u1", {"password": "Yeni-sifre-1"})


def test_breached_password_does_not_spend_the_code(db, redeem, monkeypatch):
    monkeypatch.setattr(password_breach, "is_breached", AsyncMock(return_value=True))
    assert TestClient(app).post(RESET, json={"token_hash": HASH, "new_password": "password1"}).status_code == 422
    redeem.assert_not_called()


def test_used_code_is_rejected(db, redeem):
    redeem.side_effect = AuthApiError("Token has expired or is invalid", 403, "otp_expired")
    assert TestClient(app).post(RESET, json={"token_hash": HASH, "new_password": "Yeni-sifre-1"}).status_code == 401
    db.auth.admin.update_user_by_id.assert_not_called()


@pytest.mark.parametrize("tokens", [{}, {"token_hash": HASH, "access_token": "x" * 20}])
def test_exactly_one_token_is_required(db, redeem, tokens):
    assert TestClient(app).post(RESET, json={**tokens, "new_password": "Yeni-sifre-1"}).status_code == 422
