"""2026-12-10 uçtan uca denemesinde çıkan hataların testleri."""
import asyncio
from unittest.mock import MagicMock

import pytest

from app.services import analytics, job_service, skill_matching
from app.services import question_bank_admin_service as admin_service
from app.services.ats_service import _QUANT_RE, fold
from app.services.plain_text import strip_bold, strip_bold_stream


# --- soru bankası: model soğukken de soru eklenir, vektör arkadan yazılır ---

def _bank(monkeypatch):
    fake, q = MagicMock(), MagicMock()
    for name in ("insert", "update", "select", "eq", "is_"):
        getattr(q, name).return_value = q
    q.execute.return_value = MagicMock(data=[{"id": "q1", "question_text": "Yeni soru"}])
    fake.table.return_value = q
    monkeypatch.setattr(admin_service, "supabase", fake)
    return q


async def _drain():
    while admin_service._background:
        await asyncio.gather(*admin_service._background)


async def _create():
    await admin_service.create_question("r", "t", None, "Yeni soru", [], None, True)
    await _drain()


def test_create_question_uses_only_local_model(monkeypatch):
    q = _bank(monkeypatch)
    monkeypatch.setattr(admin_service, "embed_text_local_if_ready", lambda *a: [0.5])
    asyncio.run(_create())
    record = q.insert.call_args.args[0]
    assert record["embedding_local"] == [0.5] and "embedding" not in record
    q.update.assert_not_called()


@pytest.mark.parametrize("update", [False, True])
def test_cold_model_fills_embedding_in_background(monkeypatch, update):
    q = _bank(monkeypatch)
    monkeypatch.setattr(admin_service, "embed_text_local_if_ready", lambda *a: None)
    monkeypatch.setattr(admin_service, "embed_text_local", lambda *a: [0.7])

    async def _update():
        await admin_service.update_question("q1", {"question_text": "Yeni soru"})
        await _drain()

    asyncio.run(_update() if update else _create())
    if update:  # eski metnin vektörü önce silinir
        assert q.update.call_args_list[0].args[0]["embedding_local"] is None
    assert q.update.call_args.args[0] == {"embedding_local": [0.7]}
    q.eq.assert_any_call("question_text", "Yeni soru")


# --- ölçülebilir başarılar ---

@pytest.mark.parametrize("text", [
    "yanıt süresini %40 düşürdüm", "yanıt süresini yüzde 30 azalttım", "5 kişilik ekibe liderlik ettim",
    "120 test yazdım", "12 projede çalıştım", "10.000 kullanıcıya ulaştı", "3 ayda tamamladım", "served 2000 users",
])
def test_quantified_achievements_are_found(text):
    assert len(_QUANT_RE.findall(fold(text))) == 1


@pytest.mark.parametrize("text", ["2019 - 2023 Projeler", "2023\nProjeler", "2024 test otomasyonu kursu", "3 ayrı konu", "Python 3"])
def test_years_and_plain_numbers_are_not_achievements(text):
    assert _QUANT_RE.findall(fold(text)) == []


# --- kalın yazı işaretleri ---

BOLD = [
    ("Güzel. **GIL nedir?**", "Güzel. GIL nedir?"),
    ("**Decorator**'lar ve **closure** nedir?", "Decorator'lar ve closure nedir?"),
    ("*args ve **kwargs farkı nedir?", "*args ve **kwargs farkı nedir?"),
    ("f(**a) ile g(**b) farkı", "f(**a) ile g(**b) farkı"),
    ("`**kwargs` ve **sözlük** açma", "`**kwargs` ve sözlük açma"),
    ("2 ** 3 ve x**2 + y**2", "2 ** 3 ve x**2 + y**2"),
    ("**açık kalan\nsatır** sonu", "**açık kalan\nsatır** sonu"),
    ("sonda **", "sonda **"), ("sonda *", "sonda *"), ("****", "****"), ("", ""),
]


@pytest.mark.parametrize("raw, clean", BOLD)
def test_bold_markers_are_removed_whole_and_streamed(raw, clean):
    assert strip_bold(raw) == clean

    async def collect(size):
        async def deltas():
            for i in range(0, len(raw), size):
                yield raw[i:i + size]
        return "".join([d async for d in strip_bold_stream(deltas())])

    for size in (1, 2, 3, 5, 100):
        assert asyncio.run(collect(size)) == clean


# --- "FastAPI veya Django" ---

def _match(skills, groups, cv):
    return skill_matching.compute_match({"required_skills": skills, "skill_alternatives": groups}, {"skills": cv}, "")


def test_alternative_skills_count_as_one_requirement():
    m = _match(["Python", "FastAPI", "Django"], [["FastAPI", "Django"]], ["Python", "FastAPI"])
    assert m["match_score"] == 100 and m["missing_required"] == []
    assert [i["skill"] for i in m["required"]] == ["Python", "FastAPI veya Django"]


def test_missing_alternatives_are_one_gap_and_roadmap_accepts_either():
    m = _match(["Python", "FastAPI", "Django"], [["FastAPI", "Django"]], ["Python"])
    assert m["match_score"] == 50 and m["missing_required"] == ["FastAPI veya Django"]
    roadmap = job_service._clean_roadmap([{"skill": "Django"}, {"skill": "Rust"}], m["missing_required"], m["missing_required"])
    assert [(r["skill"], r["priority"]) for r in roadmap] == [("Django", "yüksek")]


@pytest.mark.parametrize("groups", [None, [], "x", [["FastAPI", "Uydurma"]], [None, [1, 2]]])
def test_invalid_alternative_groups_change_nothing(groups):
    assert len(_match(["FastAPI", "Django"], groups, ["FastAPI"])["required"]) == 2


def test_requirements_schema_tolerates_bad_alternatives():
    parse = job_service.JobRequirements.model_validate
    assert parse({"skill_alternatives": [["A", "B"], ["tek"], "x"]}).skill_alternatives == [["A", "B"]]
    assert parse({"skill_alternatives": None}).skill_alternatives == []


# --- yeniden denenen video analizi ---

def test_status_update_clears_previous_error(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr("app.core.database.sync_supabase", db)
    analytics._update_analysis_status("i1", "processing")
    assert db.table.return_value.upsert.call_args.args[0]["error_message"] is None
