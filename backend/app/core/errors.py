"""
Hata yanıtlarında kullanıcıya ne gösterileceğinin tek kuralı.

Servisler kullanıcıya gösterilecek durumları ValueError/LookupError/PermissionError
ya da kendi hata sınıflarıyla, Türkçe bir mesajla bildirir. Aynı türleri kütüphaneler
de fırlatır (JSONDecodeError bir ValueError, dosya izni hatası bir PermissionError'dır);
onların metni veritabanı, dosya yolu ya da sağlayıcı ayrıntısı taşıyabilir.
Gizlenen her hata, izi sürülebilsin diye tam haliyle loglanır.
"""
import logging

logger = logging.getLogger(__name__)

SERVICE_UNAVAILABLE = "Hizmet şu an kullanılamıyor. Lütfen biraz sonra tekrar deneyin."
REQUEST_FAILED = "İşlem tamamlanamadı. Bilgileri kontrol edip tekrar deneyin."


def _is_deliberate(error: Exception) -> bool:
    if type(error).__module__.startswith("app."):
        return True
    if type(error) is PermissionError:
        return error.errno is None  # errno varsa işletim sisteminden gelmiştir
    return type(error) in (ValueError, LookupError)


def user_message(error: Exception, fallback: str | None = None) -> str:
    """Bilerek yazılmış mesajı döner; değilse hatayı loglar ve genel mesaj döner."""
    if _is_deliberate(error) and str(error):
        return str(error)
    return hidden(error, fallback or (SERVICE_UNAVAILABLE if isinstance(error, RuntimeError) else REQUEST_FAILED))


def hidden(error: Exception, message: str) -> str:
    """Beklenmeyen hatayı loglar, kullanıcıya yalnızca `message` gösterilir."""
    logger.error("Kullanıcıya gizlenen hata: %s", message, exc_info=error)
    return message
