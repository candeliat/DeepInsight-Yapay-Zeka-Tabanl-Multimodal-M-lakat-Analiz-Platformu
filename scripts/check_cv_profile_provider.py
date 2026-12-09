"""Real provider check with synthetic CV text; no real user data or DB writes."""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / "backend"))
os.environ["LLM_USAGE_PERSIST"] = "false"
from app.services.llm_service import llm_service
from app.services.cv_analysis_service import CVProfile
from app.services.prompts.cv_v1 import build_cv_profile_prompt, build_cv_user_message

SAMPLE = """Deniz Demo
ÖZET
Python ve FastAPI ile web uygulamaları geliştiren yazılım geliştirici.
DENEYİM
Backend Developer - Demo Yazılım (2022 - 2025)
Python ve FastAPI ile REST API geliştirdim. PostgreSQL sorgularını optimize ederek yanıt süresini yüzde 30 azalttım.
Docker ile dağıtım süreçlerini otomatikleştirdim. Pytest ile 120 otomatik test yazdım.
EĞİTİM
Demo Üniversitesi - Bilgisayar Mühendisliği (2018 - 2022)
BECERİLER
Python, FastAPI, PostgreSQL, Docker, Git, Pytest, SQL
PROJELER
Randevu uygulaması: FastAPI ve PostgreSQL ile geliştirildi.
DİLLER
Türkçe, İngilizce B2
"""

async def main():
    started = time.monotonic()
    try:
        raw = await llm_service.generate_json(build_cv_profile_prompt(), build_cv_user_message(SAMPLE),
                                              purpose="cv_profile", max_tokens=6000)
        profile = CVProfile.model_validate(raw)
        report = {"passed": any("python" in skill.lower() for skill in profile.skills),
                  "skills": len(profile.skills), "experience": len(profile.experience),
                  "seconds": round(time.monotonic() - started, 2)}
        (root / ".artifacts/cv-provider-check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
        if not report["passed"]:
            raise SystemExit(1)
    finally:
        await llm_service.client.close()

if __name__ == "__main__":
    asyncio.run(main())
