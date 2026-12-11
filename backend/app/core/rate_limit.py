"""
İstek sınırları (kayan pencere, süreç içi): kullanıcı, istemci adresi ve hesap başına.

LLM, OCR, Whisper ve video analizi çağıran uç noktalar hem ücretsiz model kotasını hem
makineyi tüketir; tek bir kullanıcının (ya da sızmış bir token'ın) döngüyle istek atması
herkesi yavaşlatıyordu. Sınır aşılınca 429 + Retry-After döner.

Giriş, kayıt ve şifre uçları oturumsuz çalıştığı için adres ve hesap (e-posta) başına
sınırlanır. Adres sınırları geniştir: bir sınıf ya da kurum tek adresten çıkabilir.

Süreç içidir: birden çok backend örneği çalıştırılırsa her örnek kendi sayacını tutar
(o durumda Redis gibi paylaşılan bir sayaca taşınmalı).
"""
import ipaddress
import logging
import math
import threading
import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict, Optional, Sequence, Tuple

from fastapi import Depends, HTTPException, Request, status

from app.api.dependencies.auth import get_current_user
from app.api.schemas.user import UserProfile
from app.core.config import settings


logger = logging.getLogger(__name__)


class SlidingWindowLimiter:
    def __init__(self, limits: Sequence[Tuple[int, float]], clock: Callable[[], float] = time.monotonic):
        self.limits = [(n, w) for n, w in limits if n > 0]
        self.clock = clock
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._swept_at = clock()

    def hit(self, key: str) -> Optional[float]:
        """İsteği sayar; sınır aşıldıysa saymaz ve kaç saniye sonra denenebileceğini döner."""
        if not self.limits:
            return None
        longest = max(w for _, w in self.limits)
        with self._lock:
            now = self.clock()
            if now - self._swept_at > 60:
                # Bir daha gelmeyen anahtarlar (rastgele e-posta/adres) bellekte birikmesin.
                self._swept_at = now
                for old in [k for k, h in self._hits.items() if not h or h[-1] <= now - longest]:
                    del self._hits[old]
            hits = self._hits[key]
            while hits and hits[0] <= now - longest:
                hits.popleft()
            retry_after = 0.0
            for limit, window in self.limits:
                recent = [t for t in hits if t > now - window]
                if len(recent) >= limit:
                    retry_after = max(retry_after, recent[-limit] + window - now)
            if retry_after > 0:
                return retry_after
            hits.append(now)
            return None


_llm_limiter = SlidingWindowLimiter([
    (settings.RATE_LIMIT_AI_PER_MINUTE, 60.0),
    (settings.RATE_LIMIT_AI_PER_HOUR, 3600.0),
])


async def ai_rate_limit(current_user: UserProfile = Depends(get_current_user)) -> None:
    """Yapay zekâ/ağır işlem yapan uç noktalara `dependencies=[Depends(ai_rate_limit)]` ile eklenir."""
    retry_after = _llm_limiter.hit(current_user.id)
    if retry_after is not None:
        raise _too_many(retry_after)


def _too_many(retry_after: float) -> HTTPException:
    seconds = max(1, math.ceil(retry_after))
    wait = f"{seconds} saniye" if seconds < 120 else f"{math.ceil(seconds / 60)} dakika"
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Kısa sürede çok fazla istek gönderdiniz. Lütfen {wait} sonra tekrar deneyin.",
        headers={"Retry-After": str(seconds)},
    )


# --- adres ve hesap sınırları ---

_MIN, _HOUR = 60.0, 3600.0
_address_limiters: Dict[str, SlidingWindowLimiter] = {
    "api": SlidingWindowLimiter([(settings.RATE_LIMIT_IP_PER_MINUTE, _MIN)]),
    "upload": SlidingWindowLimiter([(60, _MIN)]),
    "login": SlidingWindowLimiter([(60, 5 * _MIN), (300, _HOUR)]),
    "register": SlidingWindowLimiter([(40, _HOUR), (100, 24 * _HOUR)]),
    "forgot": SlidingWindowLimiter([(20, _HOUR)]),
    "reset": SlidingWindowLimiter([(30, 15 * _MIN)]),
    "refresh": SlidingWindowLimiter([(120, _MIN)]),
    "analysis_login": SlidingWindowLimiter([(60, 5 * _MIN)]),
}
# Tek adresten tek hesaba yapılan denemeler sıkı sınırlanır. Hesabın toplam sınırı daha geniştir:
# başkası, e-postasını bildiği birini kolayca kilitleyemesin.
_pair_limiters: Dict[str, SlidingWindowLimiter] = {
    "login": SlidingWindowLimiter([(10, 5 * _MIN)]),
    "forgot": SlidingWindowLimiter([(3, 15 * _MIN)]),
}
_account_limiters: Dict[str, SlidingWindowLimiter] = {
    "login": SlidingWindowLimiter([(100, _HOUR)]),
    "forgot": SlidingWindowLimiter([(10, _HOUR)]),
}


def client_address(scope) -> str:
    """
    İstemcinin adresi. X-Forwarded-For'un solunu istemci uydurabilir; güvenilir vekil kendi gördüğü
    adresi sağa ekler, bu yüzden sağdan ilk genel adres alınır. IPv6'da bir abone bütün /64 bloğunu
    kullanabildiği için blok tek adres sayılır.
    """
    forwarded = ",".join(v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"x-forwarded-for")
    for part in reversed(forwarded.split(",")):
        try:
            ip = ipaddress.ip_address(part.strip())
        except ValueError:
            continue
        if ip.is_global:
            return str(ip) if ip.version == 4 else str(ipaddress.ip_network((ip, 64), strict=False))
    return (scope.get("client") or ("bilinmiyor", 0))[0]


def _masked(address: str) -> str:
    """Günlük için: IPv4'ün son bölümü gizlenir (IPv6 zaten /64 bloğudur)."""
    return address.rsplit(".", 1)[0] + ".x" if address.count(".") == 3 else address


def _hit(limiter: Optional[SlidingWindowLimiter], key: str, name: str, address: str) -> None:
    retry_after = limiter.hit(key) if limiter else None
    if retry_after is not None:
        logger.warning("[istek-siniri] %s sınırı aşıldı (adres=%s)", name, _masked(address))
        raise _too_many(retry_after)


def limit_address(action: str, address: str) -> None:
    _hit(_address_limiters.get(action), address, action, address)


def limit_auth(request: Request, action: str, email: Optional[str] = None) -> None:
    """Oturumsuz kimlik uçları için; sınır aşıldıysa 429 fırlatır."""
    address = client_address(request.scope)
    limit_address(action, address)
    if email:
        account = email.strip().lower()
        _hit(_pair_limiters.get(action), f"{address}|{account}", f"{action}/adres+hesap", address)
        _hit(_account_limiters.get(action), account, f"{action}/hesap", address)
