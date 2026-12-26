import logging
import os
import sys

# Windows'ta çıktı bir dosyaya/boruya yönlendiğinde kodlama sistem kod sayfası (cp1254) olur:
# DeepFace içe aktarılırken bastığı "⚠️" uyarısı UnicodeEncodeError fırlatıp video analizini
# düşürüyordu; Türkçe log satırları da bozuk yazılıyordu. Çıktı UTF-8'e alınır, kodlanamayan
# karakter çökme yerine değiştirilir. Linux/Docker'da zaten UTF-8 olduğundan etkisizdir.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# Uygulama logları (app.*) için yapılandırma; router import'larından ÖNCE olmalı ki modüller
# yüklenirken yazılan loglar da görünsün. Önceden hiç yapılandırılmadığı için tüm
# logger.info kayıtları (LLM token kullanımı dahil) kayboluyordu. Seviye: LOG_LEVEL (varsayılan INFO).
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

from contextlib import asynccontextmanager  # noqa: E402

from fastapi import Depends, FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.deployment import deployment_policy  # noqa: E402
from app.core.request_guard import RequestGuardMiddleware  # noqa: E402
from app.api.dependencies.path_ids import validate_path_ids  # noqa: E402
from app.api.routes import interview, auth, users, analytics, question_bank_admin, organizations, cv, jobs, progress, assignments, notifications, pilot, account, admin, feedback  # noqa: E402

@asynccontextmanager
async def lifespan(_app):
    import asyncio
    from app.services import analysis_queue
    # Önceki süreçte yarıda kalan analizler sonsuza kadar "işleniyor" görünmesin.
    await asyncio.to_thread(analysis_queue.recover_after_restart)
    yield


allowed_origins, docs_enabled = deployment_policy(
    settings.APP_ENV, settings.CORS_ORIGINS, settings.PASSWORD_RESET_REDIRECT,
)

app = FastAPI(
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
    openapi_url="/openapi.json" if docs_enabled else None,
    lifespan=lifespan,
    dependencies=[Depends(validate_path_ids)],
    title="DeepInsight Backend API",
    description="Centralized Python Backend for DeepInsight built with FastAPI",
    version="1.0.0"
)

# CORS'tan önce eklenir, yani içeride kalır: 413/429 yanıtlarını tarayıcı da okuyabilsin.
app.add_middleware(RequestGuardMiddleware)

# Native mobile clients do not require CORS; web origins must be explicit.
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False, # True iken wildcard kullanılamaz
    allow_methods=["*"],  # Allows all HTTP methods
    allow_headers=["*"],  # Allows all headers
    # İstek sınırı aşılınca istemci ne kadar bekleyeceğini okuyabilsin (bkz. rate_limit).
    expose_headers=["Retry-After"],
)


@app.middleware("http")
async def enforce_api_origin(request, call_next):
    # Some hosting proxies answer preflight requests and rewrite CORS headers.
    # Enforce the configured browser origins on the actual API request as well.
    origin = request.headers.get("origin")
    if request.url.path.startswith("/api/v1/") and origin and origin not in allowed_origins:
        return JSONResponse(status_code=403, content={"detail": "Browser origin is not allowed."})
    return await call_next(request)

# Include the interview router
app.include_router(interview.router, prefix="/api/v1/interview", tags=["Interview"])
app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(users.router, prefix="/api/v1/users", tags=["Users"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["Analytics"])
app.include_router(question_bank_admin.router, prefix="/api/v1/question-bank", tags=["Question Bank Admin"])
app.include_router(organizations.router, prefix="/api/v1/organizations", tags=["Organizations"])
app.include_router(cv.router, prefix="/api/v1/cv", tags=["CV"])
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["Jobs"])
app.include_router(progress.router, prefix="/api/v1/progress", tags=["Progress"])
app.include_router(assignments.router, prefix="/api/v1/assignments", tags=["Assignments"])
app.include_router(notifications.router, prefix="/api/v1/notifications", tags=["Notifications"])
app.include_router(pilot.router, prefix="/api/v1/pilot", tags=["Pilot"])
app.include_router(account.router, prefix="/api/v1/account", tags=["Account (KVKK)"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["Platform Admin"])
app.include_router(feedback.router, prefix="/api/v1/feedback", tags=["Feedback"])

@app.get("/")
def root():
    """
    Health check or root endpoint.
    """
    return {"status": "ok", "message": "DeepInsight API is running"}


@app.get("/api/v1/health")
async def health():
    """Veritabanına tek satırlık bir sorgu atar. GitHub'daki zamanlanmış görev bunu çağırır
    (.github/workflows/uyanik-tut.yml): ücretsiz Supabase projesi boşta kalınca duraklatılıyor,
    Hugging Face sunucusu da uyuyor. Yanıtta veri yoktur, yalnızca durum."""
    import asyncio
    from app.core.database import run, supabase

    if not supabase:
        return JSONResponse(status_code=503, content={"status": "error", "database": "yapılandırılmamış"})
    try:
        await asyncio.wait_for(run(supabase.table("question_bank").select("id").limit(1)), timeout=15)
    except Exception as e:
        logging.getLogger(__name__).warning("Sağlık kontrolü: veritabanına ulaşılamadı: %s", type(e).__name__)
        return JSONResponse(status_code=503, content={"status": "error", "database": "ulaşılamıyor"})
    return {"status": "ok", "database": "ok"}
