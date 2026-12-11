"""
Yetki testi: bir kullanıcı başkasının verisine ulaşabiliyor mu?

Yerel API'ye (test veritabanına bağlı) karşı çalışır, canlı veritabanında çalışmayı reddeder.
Geçici hesaplar ve kayıtlar oluşturur, iş bitince hepsini siler. Şifreler rastgele üretilir,
hiçbir yere yazılmaz.

  A: 1. kurumun yöneticisi; görüşme, CV, ilan, eşleşme, geri bildirim, bildirim sahibi
  C: 1. kurumda aday (ilerlemesini paylaşmıyor)
  B: 2. kurumun yöneticisi; dışarıdan biri

Kullanım (önce backend/ içinden yerel API'yi başlatın):
  D:/pyenv/di/Scripts/python.exe scripts/check_authorization.py --api http://127.0.0.1:8123
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx
from dotenv import dotenv_values
from supabase import create_client

ROOT = Path(__file__).resolve().parents[1]
DENIED = {400, 401, 403, 404, 405, 409, 422}


def load_test_env() -> dict:
    test = dotenv_values(ROOT / "backend" / ".env")
    prod = dotenv_values(ROOT / "backend" / ".env.prod.local")
    if not test.get("SUPABASE_URL") or not test.get("SUPABASE_KEY"):
        sys.exit("backend/.env içinde SUPABASE_URL ve SUPABASE_KEY gerekli.")
    if prod.get("SUPABASE_URL") and prod["SUPABASE_URL"].rstrip("/") == test["SUPABASE_URL"].rstrip("/"):
        sys.exit("backend/.env canlı veritabanını gösteriyor; yetki testi yalnızca test veritabanında çalışır.")
    return test


class World:
    """Test hesapları ve kayıtları; temizlik için her şeyi kaydeder."""

    def __init__(self, env: dict):
        self.db = create_client(env["SUPABASE_URL"], env["SUPABASE_KEY"])
        self.env = env
        self.tag = secrets.token_hex(3)
        self.users: dict[str, dict] = {}
        self.rows: list[tuple[str, str]] = []  # (tablo, id) — ters sırayla silinir

    def user(self, name: str) -> dict:
        email = f"yetki-{name.lower()}-{self.tag}@example.com"
        password = secrets.token_urlsafe(24) + "aA1!"
        created = self.db.auth.admin.create_user({
            "email": email, "password": password, "email_confirm": True,
            "user_metadata": {"first_name": f"Yetki{name}", "last_name": "Testi"},
        })
        uid = created.user.id
        self.users[name] = {"id": uid, "email": email}
        session = create_client(self.env["SUPABASE_URL"], self.env["SUPABASE_KEY"]).auth.sign_in_with_password(
            {"email": email, "password": password})
        self.users[name]["token"] = session.session.access_token
        self.db.table("profiles").upsert({"id": uid, "email": email, "first_name": f"Yetki{name}"}).execute()
        return self.users[name]

    def insert(self, table: str, row: dict) -> str:
        row = {"id": str(uuid.uuid4()), **row}
        self.db.table(table).insert(row).execute()
        self.rows.append((table, row["id"]))
        return row["id"]

    def cleanup(self) -> list[str]:
        problems = []
        ids = [u["id"] for u in self.users.values()]
        orgs = [i for t, i in self.rows if t == "organizations"]
        # API çağrılarının yan etkileri (oluşturulan/okunan kayıtlar) de silinir.
        for table, col, values in [
            ("notifications", "user_id", ids), ("survey_responses", "user_id", ids),
            ("job_matches", "user_id", ids), ("cv_analyses", "user_id", ids),
            ("assignments", "org_id", orgs), ("org_invites", "org_id", orgs), ("question_bank", "org_id", orgs),
            ("user_consents", "user_id", ids), ("feedback", "user_id", ids), ("llm_usage", "user_id", ids),
        ]:
            if values:
                try:
                    self.db.table(table).delete().in_(col, values).execute()
                except Exception as e:  # tablo/kolon yoksa geç
                    problems.append(f"{table}: {type(e).__name__}")
        interviews = self.db.table("interviews").select("id").in_("user_id", ids).execute().data if ids else []
        iids = [r["id"] for r in interviews]
        for table in ("interview_analytics", "interview_messages"):
            if iids:
                self.db.table(table).delete().in_("interview_id", iids).execute()
        for table, _id in reversed(self.rows):
            try:
                self.db.table(table).delete().eq("id", _id).execute()
            except Exception as e:
                problems.append(f"{table}/{_id}: {type(e).__name__}")
        for table in ("interviews", "cvs", "job_postings"):
            if ids:
                self.db.table(table).delete().in_("user_id", ids).execute()
        if orgs:
            for table in ("memberships", "org_groups"):
                self.db.table(table).delete().in_("org_id", orgs).execute()
            self.db.table("organizations").delete().in_("id", orgs).execute()
        for u in self.users.values():
            try:
                self.db.table("profiles").delete().eq("id", u["id"]).execute()
                self.db.auth.admin.delete_user(u["id"])
            except Exception as e:
                problems.append(f"kullanıcı {u['email']}: {type(e).__name__}")
        return problems


def build(world: World) -> dict:
    A, B, C = world.user("A"), world.user("B"), world.user("C")
    ins = world.insert
    o1 = ins("organizations", {"name": f"Yetki Kurum 1 {world.tag}", "invite_code": f"Y1{world.tag}", "created_by": A["id"]})
    o2 = ins("organizations", {"name": f"Yetki Kurum 2 {world.tag}", "invite_code": f"Y2{world.tag}", "created_by": B["id"]})
    g1 = ins("org_groups", {"org_id": o1, "name": "Grup 1"})
    g2 = ins("org_groups", {"org_id": o2, "name": "Grup 2"})
    ins("memberships", {"org_id": o1, "user_id": A["id"], "role": "org_admin"})
    ins("memberships", {"org_id": o1, "user_id": C["id"], "role": "candidate", "group_id": g1, "share_progress": False})
    ins("memberships", {"org_id": o2, "user_id": B["id"], "role": "org_admin"})
    as1 = ins("assignments", {"org_id": o1, "created_by": A["id"], "title": "Ödev 1", "role": "Backend", "topic": "API", "group_id": g1})
    inv1 = ins("org_invites", {"org_id": o1, "email": f"davetli-{world.tag}@example.com", "role": "candidate", "invited_by": A["id"]})
    q1 = ins("question_bank", {"org_id": o1, "role": "Backend", "topic": "API", "difficulty": "ORTA", "question_type": "teknik",
                               "question_text": "Kurum içi gizli soru: REST ve GraphQL farkı nedir?", "is_active": True})
    history = [{"role": "assistant", "content": "Kendinizi tanıtır mısınız?"}]
    ia = ins("interviews", {"user_id": A["id"], "chat_history": history, "role": "Backend", "topic": "API", "status": "completed",
                            "technical_score": 70, "feedback": "A'nın gizli geri bildirimi"})
    ic = ins("interviews", {"user_id": C["id"], "org_id": o1, "chat_history": history, "role": "Backend", "topic": "API",
                            "status": "completed", "technical_score": 55, "assignment_id": as1})
    ia_open = ins("interviews", {"user_id": A["id"], "chat_history": history, "role": "Backend", "topic": "API", "status": "in_progress"})
    ins("interview_analytics", {"interview_id": ia, "analysis_status": "completed", "transcript": "A'nın gizli dökümü"})
    cva = ins("cvs", {"user_id": A["id"], "storage_path": f"{A['id']}/yok.pdf", "original_filename": "a-cv.pdf",
                      "mime_type": "application/pdf", "size_bytes": 10, "extracted_text": "A'nın gizli CV metni", "status": "parsed",
                      "profile": {"skills": ["python"]}})
    ins("cv_analyses", {"cv_id": cva, "user_id": A["id"], "ats_score": 60, "ats_breakdown": [], "suggestions": []})
    joba = ins("job_postings", {"user_id": A["id"], "title": "A ilanı", "raw_text": "A'nın gizli ilanı: Python geliştirici",
                                "requirements": {"skills": ["python"]}})
    jobb = ins("job_postings", {"user_id": B["id"], "title": "B ilanı", "raw_text": "B'nin ilanı: Python geliştirici",
                                "requirements": {"skills": ["python"]}})
    ins("job_matches", {"user_id": A["id"], "job_id": joba, "cv_id": cva, "match_score": 50, "breakdown": {}, "roadmap": []})
    fba = ins("feedback", {"user_id": A["id"], "kind": "bug", "title": "A geri bildirimi", "description": "A'nın gizli notu"})
    na = ins("notifications", {"user_id": A["id"], "kind": "assignment_new", "title": "A bildirimi", "dedupe_key": f"y-{world.tag}"})
    return dict(A=A, B=B, C=C, o1=o1, o2=o2, g1=g1, g2=g2, as1=as1, inv1=inv1, q1=q1, ia=ia, ic=ic, ia_open=ia_open,
                cva=cva, joba=joba, jobb=jobb, fba=fba, na=na)


def probes(w: dict) -> list[tuple]:
    """(saldıran, yöntem, yol, gövde/parametre, açıklama). Hepsi reddedilmeli."""
    o1, A, C = w["o1"], w["A"], w["C"]
    tiny = {"file": ("kayit.webm", b"\x1a\x45\xdf\xa3" + b"0" * 64, "video/webm")}
    p = []
    for who in ("B", "C"):
        p += [
            (who, "GET", f"/api/v1/interview/{w['ia']}", None, "başkasının görüşmesi"),
            (who, "DELETE", f"/api/v1/interview/{w['ia']}", None, "başkasının görüşmesini silme"),
            (who, "POST", f"/api/v1/interview/{w['ia_open']}/finish", {}, "başkasının görüşmesini bitirme"),
            (who, "POST", "/api/v1/interview/chat/stream", {"json": {"interview_id": w["ia_open"], "message": "merhaba"}}, "başkasının görüşmesine cevap yazma"),
            (who, "GET", f"/api/v1/analytics/results/{w['ia']}", None, "başkasının video analizi"),
            (who, "GET", f"/api/v1/analytics/status/{w['ia']}", None, "başkasının analiz durumu"),
            (who, "POST", f"/api/v1/analytics/analyze/{w['ia']}", {"files": tiny}, "başkasının görüşmesine kayıt yükleme"),
            (who, "GET", f"/api/v1/cv/{w['cva']}", None, "başkasının CV'si"),
            (who, "GET", f"/api/v1/cv/{w['cva']}/analysis", None, "başkasının CV analizi"),
            (who, "POST", f"/api/v1/cv/{w['cva']}/analyze", {}, "başkasının CV'sini analiz ettirme"),
            (who, "DELETE", f"/api/v1/cv/{w['cva']}", None, "başkasının CV'sini silme"),
            (who, "GET", f"/api/v1/jobs/{w['joba']}", None, "başkasının ilanı"),
            (who, "DELETE", f"/api/v1/jobs/{w['joba']}", None, "başkasının ilanını silme"),
            (who, "GET", f"/api/v1/jobs/{w['joba']}/match", {"params": {"cv_id": w["cva"]}}, "başkasının eşleşmesi"),
            (who, "POST", f"/api/v1/jobs/{w['joba']}/match", {"json": {"cv_id": w["cva"]}}, "başkasının ilan+CV'si ile eşleşme"),
            (who, "POST", f"/api/v1/jobs/{w['jobb']}/match", {"json": {"cv_id": w["cva"]}}, "kendi ilanı + başkasının CV'si"),
            (who, "POST", f"/api/v1/jobs/{w['joba']}/cover-letter", {"json": {"cv_id": w["cva"]}}, "başkasının verisiyle ön yazı"),
            (who, "POST", "/api/v1/interview/start", {"json": {"role": "Backend", "topic": "API", "cv_id": w["cva"]}}, "başkasının CV'siyle görüşme başlatma"),
            (who, "POST", "/api/v1/interview/start", {"json": {"role": "Backend", "topic": "API", "job_id": w["joba"]}}, "başkasının ilanıyla görüşme başlatma"),
            (who, "POST", "/api/v1/pilot/surveys/post-interview", {"json": {"interview_id": w["ia"], "answers": {"q1": 3}}}, "başkasının görüşmesine anket"),
            (who, "POST", "/api/v1/notifications/read", {"json": {"ids": [w["na"]]}}, "başkasının bildirimini okundu yapma"),
            (who, "PATCH", f"/api/v1/admin/feedback/{w['fba']}", {"json": {"status": "resolved"}}, "yönetici: geri bildirim güncelleme"),
            (who, "GET", "/api/v1/admin/feedback", None, "yönetici: tüm geri bildirimler"),
            (who, "GET", "/api/v1/admin/overview", None, "yönetici: genel bakış"),
            (who, "GET", "/api/v1/admin/ai-usage", None, "yönetici: yapay zekâ kullanımı"),
            (who, "GET", "/api/v1/admin/ai-inventory", None, "yönetici: model envanteri"),
            (who, "POST", "/api/v1/admin/password-reset-link", {"json": {"email": A["email"]}}, "yönetici: başkası için şifre sıfırlama bağlantısı"),
            (who, "GET", "/api/v1/pilot/report", None, "yönetici: pilot raporu"),
            (who, "GET", "/api/v1/pilot/report.csv", None, "yönetici: pilot CSV"),
            (who, "POST", "/api/v1/organizations", {"json": {"name": "Sahte kurum"}}, "yönetici: kurum oluşturma"),
            (who, "GET", "/api/v1/question-bank/questions", None, "yönetici: soru bankası"),
            (who, "POST", "/api/v1/question-bank/questions", {"json": {"role": "x1", "topic": "y1", "question_text": "Yetkisiz eklenen soru metni"}}, "yönetici: soru ekleme"),
            (who, "DELETE", f"/api/v1/question-bank/questions/{w['q1']}", None, "yönetici: soru silme"),
            (who, "GET", "/api/v1/question-bank/candidates", None, "yönetici: aday sorular"),
            (who, "GET", "/api/v1/question-bank/gaps", None, "yönetici: soru açıkları"),
        ]
    # Kurum uçları: B dışarıdan, C üye ama yönetici değil.
    org_admin_only = [
        ("GET", f"/api/v1/organizations/{o1}/members", None),
        ("PATCH", f"/api/v1/organizations/{o1}", {"json": {"name": "Ele geçirildi"}}),
        ("PATCH", f"/api/v1/organizations/{o1}/members/{C['id']}", {"json": {"role": "org_admin"}}),
        ("DELETE", f"/api/v1/organizations/{o1}/members/{A['id']}", None),
        ("PUT", f"/api/v1/organizations/{o1}/members/{C['id']}/group", {"json": {"group_id": None}}),
        ("GET", f"/api/v1/organizations/{o1}/members/{C['id']}/progress", None),
        ("GET", f"/api/v1/organizations/{o1}/overview", None),
        ("GET", f"/api/v1/organizations/{o1}/usage", None),
        ("GET", f"/api/v1/organizations/{o1}/report.pdf", None),
        ("GET", f"/api/v1/organizations/{o1}/export/members.csv", None),
        ("GET", f"/api/v1/organizations/{o1}/assignments", None),
        ("POST", f"/api/v1/organizations/{o1}/assignments", {"json": {"title": "Sahte ödev", "role": "Backend", "topic": "API"}}),
        ("GET", f"/api/v1/organizations/{o1}/assignments/{w['as1']}/students", None),
        ("GET", f"/api/v1/organizations/{o1}/assignments/{w['as1']}/export.csv", None),
        ("POST", f"/api/v1/organizations/{o1}/assignments/{w['as1']}/remind", {}),
        ("DELETE", f"/api/v1/organizations/{o1}/assignments/{w['as1']}", None),
        ("POST", f"/api/v1/organizations/{o1}/groups", {"json": {"name": "Sahte grup"}}),
        ("DELETE", f"/api/v1/organizations/{o1}/groups/{w['g1']}", None),
        ("GET", f"/api/v1/organizations/{o1}/invites", None),
        ("POST", f"/api/v1/organizations/{o1}/invites", {"json": {"rows": [{"email": "sahte@example.com"}]}}),
        ("DELETE", f"/api/v1/organizations/{o1}/invites/{w['inv1']}", None),
        ("POST", f"/api/v1/organizations/{o1}/invite-code/rotate", {}),
        ("GET", f"/api/v1/organizations/{o1}/questions", None),
        ("POST", f"/api/v1/organizations/{o1}/questions", {"json": {"role": "x1", "topic": "y1", "question_text": "Yetkisiz kurum sorusu metni"}}),
        ("PATCH", f"/api/v1/organizations/{o1}/questions/{w['q1']}", {"json": {"question_text": "Değiştirildi değiştirildi"}}),
        ("DELETE", f"/api/v1/organizations/{o1}/questions/{w['q1']}", None),
    ]
    for who in ("B", "C"):
        for m, path, body in org_admin_only:
            p.append((who, m, path, body, f"kurum yönetimi ({'dışarıdan' if who == 'B' else 'aday üye'})"))
    p += [
        ("B", "GET", f"/api/v1/organizations/{o1}", None, "üyesi olmadığı kurumun bilgisi"),
        ("B", "PUT", f"/api/v1/organizations/{o1}/me/sharing", {"json": {"share_progress": True}}, "üyesi olmadığı kurumda paylaşım"),
        ("B", "POST", f"/api/v1/organizations/invites/{w['inv1']}/accept", None, "başkasına gelen daveti kabul etme"),
        ("B", "POST", "/api/v1/interview/start", {"json": {"role": "Backend", "topic": "API", "org_id": o1}}, "üyesi olmadığı kurum adına görüşme"),
        ("B", "POST", "/api/v1/interview/start", {"json": {"role": "Backend", "topic": "API", "assignment_id": w["as1"]}}, "başka kurumun ödevi"),
        ("B", "POST", "/api/v1/interview/start", {"json": {"role": "Backend", "topic": "API", "question_ids": [w["q1"]]}}, "başka kurumun gizli sorusu"),
        ("B", "POST", f"/api/v1/organizations/{w['o2']}/assignments", {"json": {"title": "Grup karışıklığı", "role": "Backend", "topic": "API", "group_id": w["g1"]}}, "kendi kurumunda başka kurumun grubu"),
        ("A", "GET", f"/api/v1/organizations/{o1}/members/{C['id']}/progress", None, "yönetici, paylaşmayan adayın ilerlemesi"),
        ("A", "GET", f"/api/v1/interview/{w['ic']}", None, "yönetici, adayın görüşmesini doğrudan açma"),
        ("A", "GET", f"/api/v1/analytics/results/{w['ic']}", None, "yönetici, adayın video analizi"),
    ]
    return p


def owner_checks(w: dict) -> list[tuple]:
    """Sahip kendi verisini açabilmeli; açamıyorsa ret testleri bir şey kanıtlamaz."""
    return [
        ("A", "GET", f"/api/v1/interview/{w['ia']}", None, "kendi görüşmesi"),
        ("A", "GET", f"/api/v1/analytics/results/{w['ia']}", None, "kendi analizi"),
        ("A", "GET", f"/api/v1/cv/{w['cva']}", None, "kendi CV'si"),
        ("A", "GET", f"/api/v1/cv/{w['cva']}/analysis", None, "kendi CV analizi"),
        ("A", "GET", f"/api/v1/jobs/{w['joba']}", None, "kendi ilanı"),
        ("A", "GET", f"/api/v1/jobs/{w['joba']}/match", {"params": {"cv_id": w["cva"]}}, "kendi eşleşmesi"),
        ("A", "GET", f"/api/v1/organizations/{w['o1']}/members", None, "kurum üyeleri"),
        ("A", "GET", f"/api/v1/organizations/{w['o1']}/assignments/{w['as1']}/students", None, "ödev öğrencileri"),
        ("A", "GET", f"/api/v1/organizations/{w['o1']}/questions", None, "kurum soruları"),
        ("A", "GET", f"/api/v1/organizations/{w['o1']}/invites", None, "kurum davetleri"),
        ("C", "GET", f"/api/v1/interview/{w['ic']}", None, "aday, kendi görüşmesi"),
        ("C", "GET", "/api/v1/organizations/me", None, "aday, kendi kurumları"),
    ]


LIST_ENDPOINTS = ["/api/v1/interview/me", "/api/v1/cv", "/api/v1/jobs", "/api/v1/feedback/me", "/api/v1/notifications/me",
                  "/api/v1/progress/me", "/api/v1/progress/me/practice-set", "/api/v1/assignments/me", "/api/v1/organizations/me",
                  "/api/v1/organizations/invites/me", "/api/v1/users/me", "/api/v1/account/export", "/api/v1/pilot/me"]


def harmless(world: World, w: dict, path: str, r: httpx.Response) -> bool:
    """200 dönse de başkasına dokunmayan yanıtlar."""
    if path.endswith("/notifications/read"):
        return r.json().get("updated") == 0  # yalnızca kendi bildirimlerine uygulanır
    if path.endswith("/interview/start") and r.status_code < 300:
        # Başkasının kurum sorusu sessizce düşer; görüşme genel sorularla başlar.
        pool = world.db.table("interviews").select("question_pool").eq("id", r.json()["interview_id"]).execute().data
        return bool(pool) and w["q1"] not in json.dumps(pool[0].get("question_pool"))
    return False


def call(client: httpx.Client, w: dict, who: str, method: str, path: str, body) -> httpx.Response:
    kw = dict(body or {})
    return client.request(method, path, headers={"Authorization": f"Bearer {w[who]['token']}"}, **kw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8123")
    ap.add_argument("--keep", action="store_true", help="temizliği atla (hata ayıklama)")
    args = ap.parse_args()
    if urlparse(args.api).hostname not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("Yalnızca yerel API'ye karşı çalışır.")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    world = World(load_test_env())
    findings, notes = [], []
    try:
        w = build(world)
        secrets_of_a = [w["A"]["id"], w["A"]["email"], w["ia"], w["cva"], w["joba"], w["fba"], w["na"],
                        "A'nın gizli", "Kurum içi gizli soru"]
        with httpx.Client(base_url=args.api, timeout=60) as client:
            for who, m, path, body, why in owner_checks(w):
                r = call(client, w, who, m, path, body)
                if r.status_code >= 300:
                    notes.append(f"SAHİP AÇAMADI {r.status_code} {who} {m} {path} ({why}): {r.text[:120]}")
            for who, m, path, body, why in probes(w):
                r = call(client, w, who, m, path, body)
                # Hata yanıtları gönderilen kimliği geri yansıtabilir; sızıntı yalnızca başarılı yanıtta aranır.
                leaked = [s for s in secrets_of_a if s in r.text] if who != "A" and r.status_code < 400 else []
                ok = r.status_code < 300 and not leaked and harmless(world, w, path, r)
                if leaked or r.status_code >= 500 or (r.status_code < 300 and not ok):
                    findings.append(f"{r.status_code} {who} {m} {path} — {why}"
                                    + (f" | sızan: {leaked}" if leaked else "") + f" | {r.text[:160]}")
                elif r.status_code not in DENIED and not ok:
                    notes.append(f"beklenmeyen {r.status_code} {who} {m} {path} ({why})")
            for who in ("B", "C"):
                for path in LIST_ENDPOINTS:
                    r = call(client, w, who, "GET", path, None)
                    leaked = [s for s in secrets_of_a if s in r.text]
                    if leaked:
                        findings.append(f"LİSTE SIZINTISI {who} GET {path}: {leaked}")
                    if r.status_code >= 500:
                        notes.append(f"{r.status_code} {who} GET {path}")
        print(json.dumps({"deneme": len(probes(w)) + 2 * len(LIST_ENDPOINTS), "bulgu": findings, "not": notes},
                         ensure_ascii=False, indent=1))
    finally:
        if not args.keep:
            problems = world.cleanup()
            print("temizlik:", "tamam" if not problems else problems)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
