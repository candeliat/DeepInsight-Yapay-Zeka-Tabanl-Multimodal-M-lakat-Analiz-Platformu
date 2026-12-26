"""/api/v1/health: veritabanına dokunur, veri döndürmez, hatada 503 verir."""
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import app.core.database as database
from app.main import app


def _client(monkeypatch, execute):
    fake = MagicMock()
    fake.table.return_value.select.return_value.limit.return_value.execute = execute
    monkeypatch.setattr(database, "supabase", fake)
    return TestClient(app), fake


def test_health_queries_database_and_returns_no_data(monkeypatch):
    client, fake = _client(monkeypatch, MagicMock(return_value=MagicMock(data=[{"id": "gizli"}])))
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    fake.table.assert_called_once_with("question_bank")


def test_health_reports_unreachable_database(monkeypatch):
    client, _ = _client(monkeypatch, MagicMock(side_effect=ConnectionError("Invalid SSL certificate")))
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "ulaşılamıyor"}
    assert "SSL" not in response.text


def test_health_without_database(monkeypatch):
    monkeypatch.setattr(database, "supabase", None)
    assert TestClient(app).get("/api/v1/health").status_code == 503
