import pytest

from app.services import analysis_queue


@pytest.fixture(autouse=True)
def _no_startup_recovery(monkeypatch):
    """`with TestClient(app)` uygulamanın açılış adımını çalıştırır; o adım gerçek veritabanında
    yarıda kalan analizleri "failed" yapıp temp_uploads'u boşaltır. Testlerde asla çalışmamalı."""
    monkeypatch.setattr(analysis_queue, "recover_after_restart", lambda: 0)


@pytest.fixture(autouse=True)
def _no_llm_usage_writes(monkeypatch):
    """LLM kullanım kaydı arka planda gerçek veritabanına yazar; testlerde kapalı
    (kaydın kendisini sınayan testler bunu açıkça yeniden açar)."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "LLM_USAGE_PERSIST", False)


@pytest.fixture(autouse=True)
def _no_rate_limit_or_breach_lookup(monkeypatch):
    """Testler aynı kullanıcıyla çok istek atar (istek sınırı) ve ağa çıkmamalı (HIBP).
    Bu özellikleri sınayan testler kendi sınırlayıcısını/sahte yanıtını kurar."""
    from app.core import rate_limit
    from app.core.config import settings

    monkeypatch.setattr(rate_limit, "_llm_limiter", rate_limit.SlidingWindowLimiter([]))
    for group in ("_address_limiters", "_pair_limiters", "_account_limiters"):
        monkeypatch.setattr(rate_limit, group, {})
    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", False)


@pytest.fixture(autouse=True)
def _no_early_upload_auth(monkeypatch):
    """Yükleme testleri oturumu dependency_overrides ile taklit eder; gövdeden önceki gerçek
    token doğrulaması onları 401 ile keserdi (o adımı test_request_guard sınar)."""
    from unittest.mock import AsyncMock
    from app.core import request_guard

    monkeypatch.setattr(request_guard, "verify_upload_token", AsyncMock())
