"""
Hata yanıtları iç ayrıntı (veritabanı, dosya yolu, sağlayıcı metni) sızdırmaz;
bilerek yazılmış kullanıcı mesajları aynen geçer.

Çalıştırmak için (backend/ dizininden):
    pytest tests/test_error_messages.py -v
"""
import ast
import json
import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user, oauth2_scheme
from app.api.routes import interview as interview_routes
from app.api.schemas.user import UserProfile
from app.core.errors import REQUEST_FAILED, SERVICE_UNAVAILABLE, user_message
from app.main import app
from app.services import analysis_queue
from app.services.llm_service import LLMStreamInterrupted, LLMUnavailable

ME = UserProfile(id="u1", email="u1@x.com", created_at="2026-01-01T00:00:00Z", user_metadata={}, app_metadata={})
SECRET = 'relation "public.interviews" host=db.internal'


@pytest.fixture
def client():
    app.dependency_overrides[oauth2_scheme] = lambda: "fake-token"
    app.dependency_overrides[get_current_user] = lambda: ME
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize("error", [
    ValueError("CV bulunamadı"),
    LookupError("İlan bulunamadı"),
    PermissionError("Bu öğrenci ilerlemesini kurumla paylaşmıyor."),
    LLMUnavailable(Exception(SECRET)),
    LLMStreamInterrupted(),
])
def test_deliberate_messages_pass_through(error):
    assert user_message(error) == str(error)
    assert SECRET not in user_message(error)


def _json_error():
    try:
        json.loads("{")
    except ValueError as e:
        return e


@pytest.mark.parametrize("error,expected", [
    (_json_error(), REQUEST_FAILED),
    (KeyError("service_role"), REQUEST_FAILED),
    (PermissionError(13, "Permission denied", "/srv/app/.env"), REQUEST_FAILED),
    (RuntimeError("Supabase client is not initialized"), SERVICE_UNAVAILABLE),
])
def test_library_and_internal_errors_are_hidden_but_logged(error, expected, caplog):
    with caplog.at_level(logging.ERROR, logger="app.core.errors"):
        assert user_message(error) == expected
    assert caplog.records[-1].exc_info[1] is error


def test_fallback_is_used_for_empty_message():
    assert user_message(ValueError(), "Soru bulunamadı") == "Soru bulunamadı"


def test_unexpected_error_response_has_no_internal_detail(client, monkeypatch):
    monkeypatch.setattr(interview_routes, "get_user_interviews", AsyncMock(side_effect=Exception(SECRET)))
    r = client.get("/api/v1/interview/me")
    assert r.status_code == 500
    assert r.json() == {"detail": interview_routes.UNEXPECTED_ERROR}


def test_transcription_error_is_hidden(client, monkeypatch):
    monkeypatch.setattr(interview_routes.llm_service, "transcribe_audio", AsyncMock(side_effect=RuntimeError(SECRET)))
    r = client.post("/api/v1/interview/transcribe", files={"file": ("a.m4a", b"x", "audio/m4a")})
    assert r.status_code == 500
    assert "Ses çözümlenemedi" in r.json()["detail"] and SECRET not in r.text


def test_stored_analysis_error_is_not_shown():
    assert analysis_queue.public_error("RuntimeError: ffmpeg /tmp/x.webm") == analysis_queue.ANALYSIS_FAILED
    assert analysis_queue.public_error(analysis_queue.RESTART_MESSAGE) == analysis_queue.RESTART_MESSAGE
    assert analysis_queue.public_error(None) is None


def test_routes_never_put_the_raw_exception_in_a_response():
    """Yakalanan hata yanıta yalnızca user_message/hidden (ya da tür adı) üzerinden girebilir."""
    allowed = {"user_message", "hidden", "type"}
    leaks = []

    def uses_raw(node, name):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) in allowed:
            return False
        if isinstance(node, ast.Attribute):
            return False  # e.next_at gibi bilinen alanlar
        if isinstance(node, ast.Name):
            return node.id == name
        return any(uses_raw(child, name) for child in ast.iter_child_nodes(node))

    for path in (Path(__file__).parent.parent / "app" / "api").rglob("*.py"):
        for handler in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(handler, ast.ExceptHandler) or not handler.name:
                continue
            for call in ast.walk(handler):
                if isinstance(call, ast.Call) and getattr(call.func, "id", None) in {"HTTPException", "_sse", "JSONResponse"}:
                    if uses_raw(call, handler.name):
                        leaks.append(f"{path.name}:{call.lineno}")
    assert leaks == []
