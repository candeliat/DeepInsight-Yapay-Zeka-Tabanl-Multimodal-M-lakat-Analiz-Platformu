"""
Yol parametresindeki kayıt kimliklerini veritabanına gitmeden doğrular.

Tüm kayıt kimlikleri (interviews, cvs, jobs, organizations, ...) Postgres'te
uuid'dir. Geçersiz bir değer (ör. /interview/history) PostgREST'e ulaşınca
"invalid input syntax for type uuid" hatası rotaların genel `except Exception`
bloğuna düşüp 500 dönüyordu ve ham veritabanı mesajını kullanıcıya gösteriyordu.
Böyle bir kimlikle kayıt zaten olamayacağı için 404 doğru cevaptır.

Uygulama genelinde (FastAPI(dependencies=...)) çalışır; adı `_id` ile biten
her yol parametresine uygulanır.
"""
import uuid

from fastapi import HTTPException, Request


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True


async def validate_path_ids(request: Request) -> None:
    for name, value in request.path_params.items():
        if name.endswith("_id") and not _is_uuid(value):
            raise HTTPException(status_code=404, detail="Kayıt bulunamadı.")
