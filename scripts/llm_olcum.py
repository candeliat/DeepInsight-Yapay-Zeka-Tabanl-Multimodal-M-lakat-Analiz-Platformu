"""LLM modellerini uygulamanın kendi promptlarıyla ölçer (başarı oranı, süre, içerik doğruluğu).

Metinlerin tamamı uydurmadır; gerçek kullanıcı verisi gönderilmez, veritabanına yazılmaz.
Anahtar backend/.env içindeki LLM_API_KEY'den okunur.

  python scripts/llm_olcum.py --list                         # sağlayıcının model listesi
  python scripts/llm_olcum.py --models a/b c/d --repeat 5    # seçili modeller
  python scripts/llm_olcum.py --tasks cv cover --thinking off
  python scripts/llm_olcum.py --check --timeout 30           # haftalık görev: zincirde sorun varsa çıkış 1

Sütunlar: başarılı/deneme, medyan ve en uzun süre, hatalar, son çıktının içerik eksikleri.
"""
import argparse
import asyncio
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

os.environ["LLM_USAGE_PERSIST"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.stdout.reconfigure(encoding="utf-8")

from app.services import cover_letter_service as cover  # noqa: E402
from app.services import llm_service as llm  # noqa: E402
from app.services.cv_analysis_service import CVProfile  # noqa: E402
from app.services.job_service import JobRequirements  # noqa: E402
from app.services.prompts import build_evaluation_prompt, build_question_delivery_prompt  # noqa: E402
from app.services.prompts.cover_letter_v1 import build_cover_letter_prompt, build_cover_letter_user_message  # noqa: E402
from app.services.prompts.cv_v1 import build_cv_profile_prompt, build_cv_user_message  # noqa: E402
from app.services.prompts.job_v1 import build_job_requirements_prompt, build_job_user_message  # noqa: E402

CV = """Deniz Örnek
Ankara | [E-POSTA] | [TELEFON]
ÖZET
Üç yıldır web servisleri geliştiren yazılım geliştirici.
DENEYİM
Yazılım Geliştirici, Kuzey Yazılım A.Ş. (Haz 2022 - Devam ediyor)
- FastAPI ve PostgreSQL ile sipariş servisini geliştirdim, yanıt süresini 900 ms'den 250 ms'ye indirdim.
- Docker ve GitHub Actions ile yayın hattını kurdum.
- Çeşitli projelerde yer aldım.
Stajyer Geliştirici, Mavi Teknoloji (Tem 2021 - Eyl 2021)
- Django ile iç kullanım için envanter ekranı yazdım.
PROJELER
Kütüphane Takip: React ve FastAPI ile kitap ödünç takip uygulaması.
EĞİTİM
Örnek Üniversitesi, Bilgisayar Mühendisliği, Lisans (2018 - 2022)
BECERİLER
Python, FastAPI, Django, PostgreSQL, Docker, Git, React, Redis
DİLLER
İngilizce (B2)
"""
JOB = """Backend Geliştirici - Yeşil Vadi Teknoloji
Ödeme altyapımızı büyütecek, en az 2 yıl deneyimli bir backend geliştirici arıyoruz.
Aranan nitelikler: Python, FastAPI veya Django, PostgreSQL, Docker, REST API tasarımı.
Tercih sebebi: Kubernetes, Kafka, AWS.
Sorumluluklar: ödeme servislerini geliştirmek, test yazmak, kod incelemesi yapmak.
İyi derecede İngilizce beklenir."""
PROFILE = {
    "full_name": "Deniz Örnek", "summary": "Üç yıldır web servisleri geliştiren yazılım geliştirici.",
    "skills": ["Python", "FastAPI", "Django", "PostgreSQL", "Docker", "Git", "React", "Redis"],
    "languages": ["İngilizce (B2)"], "seniority": "ORTA", "experience_years": 3, "projects": [], "education": [],
    "experience": [{"company": "Kuzey Yazılım A.Ş.", "title": "Yazılım Geliştirici", "start": "Haz 2022",
                    "end": "Devam ediyor", "bullets": ["FastAPI ve PostgreSQL ile sipariş servisini geliştirdim."]}],
}
JOB_ROW = {"title": "Backend Geliştirici", "company": "Yeşil Vadi Teknoloji", "requirements": {
    "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker"], "nice_to_have_skills": ["Kubernetes", "Kafka"],
    "responsibilities": ["Ödeme servislerini geliştirmek"]}}
BANK_QUESTION = "PostgreSQL'de bir sorgunun yavaş olduğunu fark ettiniz. Nedenini nasıl bulursunuz?"
HISTORY = [
    {"role": "assistant", "content": "FastAPI'de dependency injection ne işe yarar?"},
    {"role": "user", "content": "Ortak işleri, mesela veritabanı oturumunu ve giriş kontrolünü, fonksiyonlara "
                                "dışarıdan vermeye yarıyor. Testte de sahte sürümüyle değiştirebiliyorum."},
    {"role": "assistant", "content": BANK_QUESTION},
    {"role": "user", "content": "EXPLAIN ANALYZE ile plana bakarım, sequential scan varsa uygun indeks eklerim."},
]


def check_cv(raw):
    p = CVProfile.model_validate(raw)
    miss = [s for s in ("FastAPI", "PostgreSQL", "Docker", "Redis") if s not in p.skills]
    if len(p.experience) != 2:
        miss.append(f"deneyim={len(p.experience)}")
    if p.full_name != "Deniz Örnek":
        miss.append(f"ad={p.full_name}")
    if not p.improvement_tips:
        miss.append("öneri yok")
    return miss


def check_job(raw):
    r = JobRequirements.model_validate(raw)
    miss = [s for s in ("Python", "PostgreSQL", "Docker") if s not in r.required_skills]
    return miss + ([] if "Kubernetes" in r.nice_to_have_skills else ["Kubernetes"])


def check_cover(raw):
    ps = [str(p) for p in raw.get("paragraphs") or []]
    if len(ps) < 2:
        raise ValueError("paragraf yok")
    words = len(" ".join(ps).split())
    return [] if 150 <= words <= 380 else [f"{words} kelime"]


def check_eval(raw):
    e = llm.InterviewEvaluation.model_validate(raw)
    if e.feedback.startswith("Değerlendirme otomatik"):
        raise ValueError("feedback yok")
    return [] if 30 <= e.technical_score <= 95 else [f"teknik={e.technical_score}"]


def system_user(system, user):
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


# ad: (amaç, mesajlar, max_tokens, sıcaklık, JSON mu, denetim)
TASKS = {
    "cv": ("cv_profile", system_user(build_cv_profile_prompt(), build_cv_user_message(CV)), 6000, 0.2, check_cv),
    "job": ("job_requirements", system_user(build_job_requirements_prompt(), build_job_user_message(JOB)), 3000, 0.2, check_job),
    "cover": ("cover_letter", system_user(
        build_cover_letter_prompt("tr", "resmi"),
        build_cover_letter_user_message(cover.build_job_facts(JOB_ROW), cover.build_cv_facts(PROFILE),
                                        ["Python", "FastAPI", "PostgreSQL", "Docker"], ["Kubernetes", "Kafka"], "")),
        6000, 0.5, check_cover),
    "eval": ("evaluation", [{"role": "system", "content": build_evaluation_prompt("Backend Geliştirici", "Python ve veritabanı")},
                            *HISTORY, {"role": "user", "content": "Mülakat sona erdi. Şimdi yalnızca JSON formatında nihai değerlendirmeni ver."}],
             2048, 0.3, check_eval),
    "question": ("question_from_bank_stream", [
        {"role": "system", "content": build_question_delivery_prompt("Backend Geliştirici", "Python", 2, 5, BANK_QUESTION)},
        *HISTORY[:2]], 256, 0.7, None),
}


async def call(service, model, task, thinking, timeout, show):
    purpose, messages, max_tokens, temperature, check = TASKS[task]
    kwargs = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature, "timeout": timeout}
    if thinking == "app":
        kwargs.update(service._generation_options(model))
    elif thinking == "off":
        kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    if check and model not in service.JSON_MODE_UNSUPPORTED:
        kwargs["response_format"] = {"type": "json_object"}
    response = await asyncio.wait_for(service.client.chat.completions.create(**kwargs), timeout)
    if check:
        value = llm._json_parser(response)
        notes = check(value)
    else:
        value = llm._text_parser("soru")(response)
        notes = [] if "yavaş" in value.lower() and "?" in value else ["soru bozulmuş"]
    if show:
        print(f"--- {model} {task}\n{value}\n")
    return notes


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--models", nargs="+", default=llm.LLMService.FREE_MODELS)
    parser.add_argument("--tasks", nargs="+", choices=TASKS, default=list(TASKS))
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--thinking", choices=["app", "off", "default"], default="app",
                        help="app: uygulamanın gönderdiği ayar, off: düşünme kapalı, default: hiç ayar yok")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--parallel", type=int, default=3, help="aynı anda kaç model ölçülür")
    parser.add_argument("--show", action="store_true", help="çıktıları da yaz")
    parser.add_argument("--check", action="store_true",
                        help="bir model bir işte denemelerin yarısından azında başarılıysa çıkış kodu 1")
    args = parser.parse_args()
    service = llm.LLMService()
    if args.list:
        print("\n".join(sorted([m.id async for m in service.client.models.list()])))
        return
    gate = asyncio.Semaphore(args.parallel)
    rows, failing = [], []
    if args.check:
        listed = {m.id async for m in service.client.models.list()}
        for model in args.models:
            if model not in listed:
                failing.append(f"{model}: sağlayıcının model listesinde yok")

    async def measure(model):
        async with gate:
            for task in args.tasks:
                times, errors, notes = [], Counter(), Counter()
                for _ in range(args.repeat):
                    started = time.monotonic()
                    try:
                        notes.update(await call(service, model, task, args.thinking, args.timeout, args.show))
                        times.append(time.monotonic() - started)
                    except Exception as e:
                        status = getattr(e, "status_code", "")
                        errors[f"{type(e).__name__}{status} {str(e)[:60] if not status else ''}".strip()] += 1
                        if status == 404:
                            break
                total = len(times) + sum(errors.values())
                speed = f"medyan {statistics.median(times):5.1f} sn, en uzun {max(times):5.1f}" if times else "-"
                print(f"{model:44}{task:9}{len(times)}/{total}  {speed}  {dict(errors) or ''} {dict(notes) or ''}", flush=True)
                rows.append((model, task, len(times), total, speed, dict(errors), dict(notes)))
                if len(times) * 2 < args.repeat:
                    failing.append(f"{model} / {task}: {len(times)}/{args.repeat} başarılı {dict(errors) or ''}")

    await asyncio.gather(*(measure(m) for m in args.models))

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("| Model | İş | Başarılı | Süre | Hatalar | Notlar |\n|---|---|---|---|---|---|\n")
            for model, task, ok, total, speed, errors, notes in sorted(rows):
                out.write(f"| {model} | {task} | {ok}/{total} | {speed} | {errors or ''} | {notes or ''} |\n")
            if failing:
                out.write("\n**Sorunlu:**\n" + "".join(f"- {f}\n" for f in failing))
    if args.check and failing:
        print("\nSORUNLU:\n" + "\n".join(failing))
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
