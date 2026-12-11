import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field, model_validator
from app.api.dependencies.auth import _TRANSIENT, get_current_user
from datetime import datetime, timezone

from app.api.schemas.user import PRIVACY_NOTICE_VERSION, UserCreate, UserLogin, TokenResponse, UserProfile
from app.core.database import aw, supabase
from app.core.rate_limit import limit_auth
from app.services import password_breach

logger = logging.getLogger(__name__)
router = APIRouter()

class RefreshTokenRequest(BaseModel):
    refresh_token: str

@router.post("/refresh", response_model=TokenResponse)
def refresh_token(body: RefreshTokenRequest, request: Request):
    """
    Supabase refresh token kullanarak yeni bir access token döndürür.
    Hem dashboard hem de mobil 401 aldığında bu endpoint'i çağırır.
    """
    limit_auth(request, "refresh")
    if not supabase:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection is not configured."
        )
    try:
        from supabase import create_client
        from app.core.config import settings
        temp_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)

        response = temp_client.auth.refresh_session(body.refresh_token)

        if not response.session:
            raise HTTPException(status_code=401, detail="Refresh token geçersiz veya süresi dolmuş.")

        return TokenResponse(
            access_token=response.session.access_token,
            refresh_token=response.session.refresh_token,
            user=response.user.model_dump() if response.user else {}
        )
    except HTTPException:
        raise
    except _TRANSIENT:
        # Kimlik servisine ulaşılamadı: refresh token geçersiz DEĞİL. 401 dönülürse istemci
        # oturumu kapatır; geçici bir ağ sorunu kullanıcıyı sistemden atmamalı.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kimlik doğrulama servisine şu an ulaşılamıyor, lütfen tekrar deneyin.",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token geçersiz veya süresi dolmuş.",
        )


async def _reject_breached_password(password: str) -> None:
    """Sızıntılarda görülmüş şifreyi reddeder (bkz. password_breach; servis yoksa geçer)."""
    if await password_breach.is_breached(password):
        raise HTTPException(status_code=422, detail=password_breach.BREACHED_MESSAGE)


@router.post("/register", response_model=dict, status_code=status.HTTP_201_CREATED)
async def register(user_data: UserCreate, request: Request):
    """
    Register a new user using Supabase Authentication.
    """
    limit_auth(request, "register")
    # Önce istemci hatası: eksik onay, sunucu yapılandırmasından bağımsız olarak 422'dir.
    if not user_data.privacy_accepted:
        raise HTTPException(status_code=422, detail="Kayıt için aydınlatma metnini okuduğunuzu onaylamanız gerekir.")

    if not supabase:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection is not configured."
        )
    await _reject_breached_password(user_data.password)

    try:
        # User metadata can store additional profile info
        user_metadata = {
            "privacy_notice_version": PRIVACY_NOTICE_VERSION,
            "privacy_accepted_at": datetime.now(timezone.utc).isoformat(),
        }
        if user_data.first_name:
            user_metadata["first_name"] = user_data.first_name
        if user_data.last_name:
            user_metadata["last_name"] = user_data.last_name
        if user_data.target:
            user_metadata["target"] = user_data.target

        # Create a fresh client so we don't pollute the global supabase client's session
        from supabase import create_client
        from app.core.config import settings
        temp_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)

        # Senkron istemci: olay döngüsünü bloklamasın.
        response = await asyncio.to_thread(temp_client.auth.sign_up, {
            "email": user_data.email,
            "password": user_data.password,
            "options": {
                "data": user_metadata
            }
        })
        
        # In a real app, you might want to return a specific profile structure
        return {"message": "User registered successfully", "user": response.user.model_dump() if response.user else None}
    except Exception:
        raise HTTPException(status_code=400, detail="Kayıt tamamlanamadı. Bilgilerinizi kontrol edip tekrar deneyin.") from None

@router.post("/login", response_model=TokenResponse)
def login(user_data: UserLogin, request: Request):
    """
    Login endpoint expecting a JSON body (for mobile/web clients).
    Returns a JWT access token.
    """
    limit_auth(request, "login", user_data.email)
    if not supabase:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection is not configured."
        )

    try:
        from supabase import create_client
        from app.core.config import settings
        temp_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        
        response = temp_client.auth.sign_in_with_password({
            "email": user_data.email,
            "password": user_data.password
        })
        
        return TokenResponse(
            access_token=response.session.access_token,
            refresh_token=response.session.refresh_token,
            user=response.user.model_dump() if response.user else {}
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-posta veya şifre hatalı ya da giriş şu an tamamlanamıyor."
        ) from None

class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Ya e-postadaki bağlantının access_token'ı ya da yöneticinin ürettiği bağlantının token_hash'i."""
    access_token: str | None = Field(default=None, min_length=10, max_length=4096)
    token_hash: str | None = Field(default=None, min_length=10, max_length=512)
    new_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def _exactly_one_token(self):
        if bool(self.access_token) == bool(self.token_hash):
            raise ValueError("Tek bir sıfırlama kodu gönderilmelidir.")
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordRequest, request: Request):
    """
    Şifre sıfırlama e-postası gönderir. Hesap var olsun olmasın aynı yanıtı döner
    (hangi e-postaların kayıtlı olduğu bu uç noktadan öğrenilemesin).
    """
    limit_auth(request, "forgot", body.email)
    try:
        from supabase import create_client
        from app.core.config import settings
        client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        client.auth.reset_password_for_email(body.email, {"redirect_to": settings.PASSWORD_RESET_REDIRECT})
    except Exception:
        logger.warning("[auth] Şifre sıfırlama e-postası gönderilemedi.", exc_info=True)
    return {"message": "Bu e-postayla kayıtlı bir hesap varsa şifre sıfırlama bağlantısı gönderildi."}


def _redeem_recovery_hash(token_hash: str):
    """Tek kullanımlık kodu harcar. Ayrı istemci: doğrulama, global istemciye kullanıcının oturumunu yazardı."""
    from supabase import create_client
    from app.core.config import settings
    client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
    return client.auth.verify_otp({"token_hash": token_hash, "type": "recovery"}).user


@router.post("/reset-password")
async def reset_password(body: ResetPasswordRequest, request: Request):
    """E-postadaki ya da yöneticinin ilettiği bağlantının kurtarma token'ıyla yeni şifre belirler."""
    limit_auth(request, "reset")
    if not supabase:
        raise HTTPException(status_code=500, detail="Database connection is not configured.")
    if body.token_hash:
        # Kod doğrulanınca harcanır: zayıf şifre yüzünden bağlantı boşa gitmesin diye önce şifre denetlenir.
        await _reject_breached_password(body.new_password)
    try:
        if body.token_hash:
            user = await asyncio.to_thread(_redeem_recovery_hash, body.token_hash)
        else:
            user = (await aw(supabase.auth.get_user(body.access_token))).user
    except _TRANSIENT:
        raise HTTPException(status_code=503, detail="Kimlik doğrulama servisine şu an ulaşılamıyor, lütfen tekrar deneyin.")
    except Exception:
        user = None
    if not user:
        raise HTTPException(status_code=401, detail="Bağlantının süresi dolmuş ya da geçersiz. Yeniden sıfırlama isteyin.")
    if body.access_token:
        await _reject_breached_password(body.new_password)
    await aw(supabase.auth.admin.update_user_by_id(user.id, {"password": body.new_password}))
    return {"message": "Şifreniz güncellendi. Yeni şifrenizle giriş yapabilirsiniz."}


@router.post("/change-password")
async def change_password(body: ChangePasswordRequest, request: Request, current_user: UserProfile = Depends(get_current_user)):
    """Oturum açıkken şifre değiştirme; mevcut şifre doğrulanır."""
    limit_auth(request, "login", current_user.email)  # çalınmış oturumla mevcut şifre denenemesin
    from supabase import create_client
    from app.core.config import settings
    def _check_current_password():
        # Ayrı (oturumsuz) senkron istemci: global istemcinin oturumunu kirletmez.
        create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY).auth.sign_in_with_password(
            {"email": current_user.email, "password": body.current_password}
        )

    try:
        await asyncio.to_thread(_check_current_password)
    except Exception:
        raise HTTPException(status_code=400, detail="Mevcut şifreniz hatalı.")
    await _reject_breached_password(body.new_password)
    await aw(supabase.auth.admin.update_user_by_id(current_user.id, {"password": body.new_password}))
    return {"message": "Şifreniz güncellendi."}


@router.post("/swagger-login", response_model=TokenResponse, include_in_schema=False)
def swagger_login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    """
    Login endpoint specifically designed for Swagger UI's OAuth2 auth flow.
    Expects application/x-www-form-urlencoded data instead of JSON.
    """
    limit_auth(request, "login", form_data.username)
    if not supabase:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database connection is not configured."
        )

    try:
        from supabase import create_client
        from app.core.config import settings
        temp_client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        
        response = temp_client.auth.sign_in_with_password({
            "email": form_data.username,  # OAuth2 uses 'username' field which is mapped to email here
            "password": form_data.password
        })
        
        return TokenResponse(
            access_token=response.session.access_token,
            refresh_token=response.session.refresh_token,
            user=response.user.model_dump() if response.user else {}
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Incorrect username or password"
        )
