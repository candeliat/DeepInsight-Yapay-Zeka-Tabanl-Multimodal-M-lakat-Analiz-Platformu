"""
Faz 4A — kurum paneli içgörüleri ve gizlilik kuralları:
  - toplu istatistikler en az MIN_COHORT öğrenci katkısıyla gösterilir,
  - öğrenci skoru yalnızca paylaşım rızasıyla görünür,
  - yalnızca kurum bağlamındaki mülakatlar sayılır,
  - rıza anahtarını yalnızca öğrencinin kendisi değiştirir.
Gerçek Supabase çağrısı yapılmaz.

Çalıştırmak için (backend/ dizininden):
    pytest tests/test_org_insights.py -v
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user, oauth2_scheme
from app.api.schemas.user import UserProfile
from app.main import app
from app.services import org_insights_service as insights
from app.services import organization_service, progress_service

NOW = datetime(2026, 10, 10, 12, 0, tzinfo=timezone.utc)
ORG = {"id": "381ad940-e7e0-579d-a966-5b8f307c3e71", "name": "Ege Kariyer", "monthly_interview_quota": 100}


def _inv(i, user, avg, day="2026-10-05"):
    return {"id": f"i{i}", "user_id": user, "role": "Dev", "topic": "React", "difficulty": "ORTA", "status": "completed",
            "technical_score": avg, "confidence_score": avg, "vocabulary_score": avg, "created_at": f"{day}T10:00:00+00:00"}


def _members(*specs):
    return [{"user_id": u, "role": r, "share_progress": s, "created_at": "2026-09-01"} for u, r, s in specs]


MEMBERS = _members(("teacher", "instructor", False), ("b77ad8c1-d898-5cce-93fe-1c87976017a1", "candidate", True), ("a1b242c7-af8a-5f45-9134-1a17c8c778d0", "candidate", False), ("s3", "candidate", False))


# --- toplu istatistik eşiği ---

def test_staff_interviews_do_not_count_toward_cohort():
    # 2 öğrenci + eğitmen: eğitmen kendi skorunu bildiği için eşiği dolduramaz (canlı raporda bulundu).
    data = {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 40), _inv(3, "teacher", 60)], "analytics": {}}
    o = insights.build_overview(ORG, MEMBERS, data, now=NOW)
    assert o["contributors"] == 2 and o["completed_count"] == 2 and o["aggregates_available"] is False
    assert o["active_students_30d"] == 2



def test_aggregates_hidden_below_min_cohort():
    data = {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 40)], "analytics": {}}
    o = insights.build_overview(ORG, MEMBERS, data, now=NOW)
    assert o["contributors"] == 2 and o["aggregates_available"] is False
    assert o["metric_means"] == {} and o["weekly"] == [] and o["topics"] == []
    assert o["completed_count"] == 2 and o["member_counts"] == {"instructor": 1, "candidate": 3}


def test_aggregates_shown_with_enough_students():
    data = {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 60), _inv(3, "s3", 70)], "analytics": {}}
    o = insights.build_overview(ORG, MEMBERS, data, now=NOW)
    assert o["aggregates_available"] is True
    assert o["metric_means"]["average"] == 70
    assert o["active_students_30d"] == 3 and o["month_interviews"] == 3


def test_weekly_average_hidden_for_small_weeks():
    data = {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80, "2026-09-21"), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 60, "2026-10-05"),
                           _inv(3, "s3", 70, "2026-10-06"), _inv(4, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 90, "2026-10-07")], "analytics": {}}
    weeks = {w["week"]: w for w in insights.build_overview(ORG, MEMBERS, data, now=NOW)["weekly"]}
    assert weeks["2026-W39"]["average"] is None and weeks["2026-W39"]["count"] == 1  # tek öğrenci -> ortalama gizli
    assert weeks["2026-W41"]["average"] == 73.3                                      # 3 öğrenci -> görünür


# --- üye satırları ---

def test_member_score_only_with_consent():
    data = {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 40), _inv(3, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 50)], "analytics": {}}
    rows = {r["user_id"]: r for r in insights.build_member_rows(MEMBERS, data, {"b77ad8c1-d898-5cce-93fe-1c87976017a1": {"email": "s1@x.com", "name": "Bir"}})}
    assert rows["b77ad8c1-d898-5cce-93fe-1c87976017a1"]["average"] == 80 and rows["b77ad8c1-d898-5cce-93fe-1c87976017a1"]["email"] == "s1@x.com"
    assert rows["a1b242c7-af8a-5f45-9134-1a17c8c778d0"]["average"] is None and rows["a1b242c7-af8a-5f45-9134-1a17c8c778d0"]["interview_count"] == 2  # katılım görünür, skor gizli
    assert [r["role"] for r in insights.build_member_rows(MEMBERS, data, {})][0] == "instructor"


def test_member_progress_requires_consent_and_membership():
    data = {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 40)], "analytics": {}}
    with pytest.raises(PermissionError):
        insights.member_progress(MEMBERS, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", data)
    with pytest.raises(ValueError):
        insights.member_progress(MEMBERS, "stranger", data)
    p = insights.member_progress(MEMBERS, "b77ad8c1-d898-5cce-93fe-1c87976017a1", data)
    assert p["completed_count"] == 1 and [t["id"] for t in p["timeline"]] == ["i1"]  # başkasının mülakatı yok


def test_fetch_org_data_counts_only_org_context(monkeypatch):
    calls = []
    monkeypatch.setattr(progress_service, "_fetch_completed", lambda filters: calls.append(filters) or {"interviews": [], "analytics": {}})
    progress_service.fetch_org_data("381ad940-e7e0-579d-a966-5b8f307c3e71")
    assert calls == [{"org_id": "381ad940-e7e0-579d-a966-5b8f307c3e71"}]


# --- HTTP ---

@pytest.fixture
def as_user(monkeypatch):
    memberships = {("381ad940-e7e0-579d-a966-5b8f307c3e71", "teacher"): "instructor", ("381ad940-e7e0-579d-a966-5b8f307c3e71", "b77ad8c1-d898-5cce-93fe-1c87976017a1"): "candidate", ("381ad940-e7e0-579d-a966-5b8f307c3e71", "a1b242c7-af8a-5f45-9134-1a17c8c778d0"): "candidate"}

    async def _get_membership(org_id, user_id):
        role = memberships.get((org_id, user_id))
        return {"role": role} if role else None

    monkeypatch.setattr(organization_service, "get_membership", _get_membership)
    monkeypatch.setattr(organization_service, "list_members", AsyncMock(return_value=MEMBERS))
    monkeypatch.setattr(organization_service, "get_organization", AsyncMock(return_value=ORG))
    monkeypatch.setattr(organization_service, "log_audit", AsyncMock(return_value=None))
    monkeypatch.setattr(progress_service, "fetch_org_data",
                        lambda org_id: {"interviews": [_inv(1, "b77ad8c1-d898-5cce-93fe-1c87976017a1", 80), _inv(2, "a1b242c7-af8a-5f45-9134-1a17c8c778d0", 40)], "analytics": {}})
    monkeypatch.setattr(insights, "get_identities", AsyncMock(side_effect=lambda ids: {uid: {"email": f"{uid}@x.com", "name": None} for uid in ids}))

    def _login(user_id):
        user = UserProfile(id=user_id, email=f"{user_id}@x.com", created_at="2026-01-01T00:00:00Z", user_metadata={}, app_metadata={})
        app.dependency_overrides[oauth2_scheme] = lambda: "fake-token"
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)

    yield _login
    app.dependency_overrides.clear()


def test_candidate_cannot_see_overview_or_members(as_user):
    client = as_user("b77ad8c1-d898-5cce-93fe-1c87976017a1")
    assert client.get("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/overview").status_code == 403
    assert client.get("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/members").status_code == 403


def test_instructor_member_list_hides_unshared_scores(as_user):
    rows = {r["user_id"]: r for r in as_user("teacher").get("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/members").json()}
    assert rows["b77ad8c1-d898-5cce-93fe-1c87976017a1"]["average"] == 80 and rows["a1b242c7-af8a-5f45-9134-1a17c8c778d0"]["average"] is None


def test_instructor_cannot_open_unshared_student_progress(as_user):
    client = as_user("teacher")
    assert client.get("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/members/a1b242c7-af8a-5f45-9134-1a17c8c778d0/progress").status_code == 403
    resp = client.get("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/members/b77ad8c1-d898-5cce-93fe-1c87976017a1/progress")
    assert resp.status_code == 200 and resp.json()["completed_count"] == 1
    organization_service.log_audit.assert_awaited()  # görüntüleme denetim kaydına yazıldı


def test_sharing_toggle_applies_to_caller_only(as_user, monkeypatch):
    setter = AsyncMock(return_value=True)
    monkeypatch.setattr(organization_service, "set_share_progress", setter)
    resp = as_user("a1b242c7-af8a-5f45-9134-1a17c8c778d0").put("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/me/sharing", json={"share_progress": True})
    assert resp.status_code == 200
    setter.assert_awaited_once_with("381ad940-e7e0-579d-a966-5b8f307c3e71", "a1b242c7-af8a-5f45-9134-1a17c8c778d0", True)


def test_non_member_cannot_toggle_sharing(as_user):
    assert as_user("stranger").put("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71/me/sharing", json={"share_progress": True}).status_code == 403


def test_only_org_admin_updates_settings(as_user):
    assert as_user("teacher").patch("/api/v1/organizations/381ad940-e7e0-579d-a966-5b8f307c3e71", json={"monthly_interview_quota": 50}).status_code == 403
