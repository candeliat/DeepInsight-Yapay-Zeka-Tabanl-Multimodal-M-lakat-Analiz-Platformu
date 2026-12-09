"""Synthetic CV round trip against the hosted API; deletes only its own CV."""
import hashlib
import io
import json
import time
from pathlib import Path
from urllib.request import urlopen
import httpx
from docx import Document
from dotenv import dotenv_values

root = Path(__file__).resolve().parent.parent
api = "https://candeliat-deneme.hf.space/api/v1"


def wait_for_deployment():
    deadline = time.monotonic() + 300
    last_stage = None
    while time.monotonic() < deadline:
        with urlopen("https://huggingface.co/api/spaces/candeliat/deneme", timeout=30) as response:
            stage = json.load(response).get("runtime", {}).get("stage")
        if stage != last_stage:
            print("Space:", stage, flush=True)
            last_stage = stage
        if stage == "RUNNING":
            with urlopen("https://huggingface.co/spaces/candeliat/deneme/resolve/main/app/services/cv_analysis_service.py", timeout=30) as response:
                remote_hash = hashlib.sha256(response.read()).digest()
            if remote_hash == hashlib.sha256((root / "backend/app/services/cv_analysis_service.py").read_bytes()).digest():
                return
        if stage in {"RUNTIME_ERROR", "BUILD_ERROR"}:
            raise SystemExit("Space deployment failed; inspect sanitized logs.")
        time.sleep(5)
    raise SystemExit("Space readiness timed out.")


def main():
    wait_for_deployment()
    values = dotenv_values(root / "backend/.env.testaccount.local")
    report, created_id = {}, None
    with httpx.Client(timeout=240) as client:
        login = client.post(api + "/auth/login", json={"email": values["TEST_EMAIL"], "password": values["TEST_PASSWORD"]})
        if login.status_code != 200:
            raise SystemExit("Test account login failed.")
        client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
        if not client.get(api + "/cv/consent").json().get("granted"):
            client.post(api + "/cv/consent").raise_for_status()
        document = Document()
        for line in ["Deniz Demo", "OZET", "Python ve FastAPI ile web uygulamalari gelistiren yazilim gelistirici.",
                     "DENEYIM", "Backend Developer - Demo Yazilim (2022 - 2025)",
                     "FastAPI REST API ve PostgreSQL sorgularini gelistirdim, yanit suresini yuzde 30 azalttim.",
                     "Docker ile dagitim sureclerini otomatiklestirdim. Pytest ile 120 otomatik test yazdim.",
                     "EGITIM", "Demo Universitesi - Bilgisayar Muhendisligi (2018 - 2022)",
                     "BECERILER", "Python, FastAPI, PostgreSQL, Docker, Git, Pytest, SQL", "DILLER", "Turkce, Ingilizce B2"]:
            document.add_paragraph(line)
        data = io.BytesIO()
        document.save(data)
        try:
            upload = client.post(api + "/cv", files={"file": ("synthetic-audit-cv.docx", data.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
            report["upload_status"] = upload.status_code
            if upload.status_code != 200:
                raise RuntimeError("Synthetic CV upload failed")
            created_id = upload.json()["id"]
            started = time.monotonic()
            analysis = client.post(api + f"/cv/{created_id}/analyze")
            report["analysis_status"] = analysis.status_code
            report["seconds"] = round(time.monotonic() - started, 2)
            if analysis.status_code != 200:
                raise RuntimeError("Hosted CV analysis failed")
            body = analysis.json()
            profile = body.get("profile") or {}
            report.update(ats_score=body.get("ats_score"), profile_present=bool(profile),
                          profile_error=bool(body.get("profile_error")), skill_count=len(profile.get("skills", [])),
                          experience_count=len(profile.get("experience", [])))
            latest = client.get(api + f"/cv/{created_id}/analysis")
            report["profile_persisted"] = latest.status_code == 200 and latest.json().get("profile") == profile
            report["passed"] = bool(profile.get("skills")) and not body.get("profile_error") and report["profile_persisted"]
        finally:
            if created_id:
                report["synthetic_cv_deleted"] = client.delete(api + f"/cv/{created_id}").status_code == 200
            (root / ".artifacts/hosted-cv-check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report, indent=2), flush=True)
    if not report.get("passed") or not report.get("synthetic_cv_deleted"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
