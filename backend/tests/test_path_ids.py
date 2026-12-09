"""
Yol parametresindeki geçersiz kayıt kimliği veritabanına gitmeden 404 döner
(önceden PostgREST'in uuid hatası 500 ve ham hata metni olarak dönüyordu).

Çalıştırmak için (backend/ dizininden):
    pytest tests/test_path_ids.py -v
"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user, oauth2_scheme
from app.api.dependencies.path_ids import validate_path_ids
from app.api.routes import interview as interview_routes
from app.api.schemas.user import UserProfile
from app.main import app

ME = UserProfile(id="u1", email="u1@x.com", created_at="2026-01-01T00:00:00Z", user_metadata={}, app_metadata={})
VALID = "3951a503-c0d4-4c41-8faa-f493677f59a7"


@pytest.fixture
def client():
    app.dependency_overrides[oauth2_scheme] = lambda: "fake-token"
    app.dependency_overrides[get_current_user] = lambda: ME
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize("method,path", [
    ("get", "/api/v1/interview/history"),
    ("delete", "/api/v1/interview/not-a-uuid"),
    ("get", "/api/v1/cv/123"),
    ("get", "/api/v1/jobs/abc"),
    ("get", "/api/v1/organizations/x/members"),
    ("get", f"/api/v1/organizations/{VALID}/members/bad/progress"),
    ("get", "/api/v1/analytics/status/' or 1=1 --"),
])
def test_invalid_id_returns_404_without_touching_the_database(client, monkeypatch, method, path):
    db = AsyncMock(side_effect=AssertionError("veritabanına gidilmemeli"))
    monkeypatch.setattr(interview_routes, "get_interview", db)
    r = getattr(client, method)(path)
    assert r.status_code == 404
    assert r.json() == {"detail": "Kayıt bulunamadı."}
    db.assert_not_called()


def test_valid_id_reaches_the_route(client, monkeypatch):
    monkeypatch.setattr(interview_routes, "get_interview", AsyncMock(side_effect=ValueError("yok")))
    r = client.get(f"/api/v1/interview/{VALID}")
    assert r.status_code == 404
    assert r.json() == {"detail": "Interview not found"}  # rotanın kendi sahiplik kontrolü


@pytest.mark.parametrize("params", [
    {},                                         # yol parametresi olmayan rota
    {"consent_type": "video"},                  # _id ile bitmeyen parametre
    {"decision": "accept", "invite_id": VALID},
])
def test_only_id_parameters_are_checked(params):
    request = SimpleNamespace(path_params=params)
    asyncio.run(validate_path_ids(request))  # hata fırlatmamalı


def test_uppercase_uuid_is_accepted():
    asyncio.run(validate_path_ids(SimpleNamespace(path_params={"cv_id": VALID.upper()})))
