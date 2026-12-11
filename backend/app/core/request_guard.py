"""
Her API isteğine, uç noktanın kodu çalışmadan önce uygulanan sınırlar.

- Adres başına genel istek sınırı (429).
- Gövde boyutu sınırı (413). FastAPI gövdeyi kimlik doğrulamadan ÖNCE okur; sınır olmadığında
  hesabı olmayan biri dev dosyalar göndererek diski doldurabiliyordu.
- Dosya yüklemelerinde oturum, gövde okunmadan doğrulanır (401).
- Yanıtlara güvenlik başlıkları eklenir.

Saf ASGI katmanıdır: akışlı (SSE) yanıtları tamponlamaz.
"""
from fastapi import HTTPException
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from app.core import rate_limit
from app.core.config import settings

API_PREFIX = "/api/v1/"
VIDEO_PREFIX = "/api/v1/analytics/analyze/"
MIB = 1024 * 1024
MAX_JSON_BYTES = 1 * MIB
# En büyük dosya (25 MB ses) + çok parçalı gövdenin kendi payı. Daha sıkı sınırlar uç noktalarda.
MAX_UPLOAD_BYTES = 26 * MIB

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    # Yanıtlar kişisel veri taşır; ara sunucu ve tarayıcı önbelleğinde kalmasın.
    "Cache-Control": "no-store",
    # JSON yanıtları başka sitelere <script>/<img> ile gömülemesin (fetch/CORS bundan etkilenmez).
    "Cross-Origin-Resource-Policy": "same-origin",
}


def body_limit(path: str, is_upload: bool) -> int:
    if not is_upload:
        return MAX_JSON_BYTES
    if path.startswith(VIDEO_PREFIX):
        from app.api.routes.analytics import MAX_FILE_SIZE_MB
        from app.services.hf_analysis_service import MAX_UPLOAD_BYTES as HF_MAX_BYTES
        limit = HF_MAX_BYTES if settings.ANALYSIS_BACKEND == "huggingface" else MAX_FILE_SIZE_MB * MIB
        return limit + MIB
    return MAX_UPLOAD_BYTES


async def verify_upload_token(authorization: str) -> None:
    from app.api.dependencies.auth import _resolve_user
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    await _resolve_user(token)


def _too_large(limit: int) -> HTTPException:
    return HTTPException(status_code=413, detail=f"Gönderilen veri çok büyük. Üst sınır: {limit // MIB} MiB")


class RequestGuardMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not (path.startswith(API_PREFIX) or path == "/"):
            if scope["type"] == "http" and path.rstrip("/") == "/analysis/login":
                # Gradio analiz ekranının tek ortak şifresi denenerek bulunamasın.
                try:
                    rate_limit.limit_address("analysis_login", rate_limit.client_address(scope))
                except HTTPException as e:
                    return await self._reject(e, scope, receive, send)
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        headers = Headers(scope=scope)
        is_upload = headers.get("content-type", "").lower().startswith("multipart/")
        limit = body_limit(path, is_upload)
        try:
            address = rate_limit.client_address(scope)
            rate_limit.limit_address("api", address)
            length = headers.get("content-length", "")
            if length.isdigit() and int(length) > limit:
                raise _too_large(limit)
            if is_upload:
                rate_limit.limit_address("upload", address)
                await verify_upload_token(headers.get("authorization", ""))
        except HTTPException as e:
            return await self._reject(e, scope, receive, send_with_headers)

        received = 0

        async def limited_receive():
            # Content-Length bildirilmemiş (parçalı) gövdeler de sınırda kesilir.
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _too_large(limit)
            return message

        await self.app(scope, limited_receive, send_with_headers)

    @staticmethod
    async def _reject(error: HTTPException, scope, receive, send):
        response = JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)
        await response(scope, receive, send)
