import os
import logging
from pathlib import Path
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

env_path = Path(__file__).resolve().parent.parent.parent / '.env'
# override=False: ortamda tanımlı değişken (sunucu/CI) .env'den önceliklidir.
load_dotenv(dotenv_path=env_path, override=False)


class Settings:
    """
    Centralized configuration management for the application.
    Reads from environment variables.
    """
    APP_ENV: str = os.getenv("APP_ENV", "development")
    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3002,http://127.0.0.1:3002,http://localhost:8081",
    )
    # Mülakat LLM motoru için OpenAI-uyumlu herhangi bir sağlayıcı (OpenRouter,
    # NVIDIA build.nvidia.com, vb.) kullanılabilir — base_url + model isimleri
    # sağlayıcıya göre değişir (bkz. llm_service.py FREE_MODELS).
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://integrate.api.nvidia.com/v1")
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY: str = os.getenv("SUPABASE_KEY", "")
    # Şifre sıfırlama e-postasındaki bağlantının açacağı web sayfası. Supabase panelinde
    # Auth -> URL Configuration -> Redirect URLs listesine eklenmiş olmalı.
    PASSWORD_RESET_REDIRECT: str = os.getenv("PASSWORD_RESET_REDIRECT", "http://localhost:3002/reset-password")
    WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "small")
    ANALYSIS_BACKEND: str = os.getenv("ANALYSIS_BACKEND", "local").strip().lower()
    HF_ANALYSIS_SPACE: str = os.getenv("HF_ANALYSIS_SPACE", "candeliat/deneme")
    HF_ANALYSIS_URL: str = os.getenv("HF_ANALYSIS_URL", "")
    HF_ANALYSIS_USERNAME: str = os.getenv("HF_ANALYSIS_USERNAME", "")
    HF_ANALYSIS_PASSWORD: str = os.getenv("HF_ANALYSIS_PASSWORD", "")
    HF_ANALYSIS_STAGE_TIMEOUT: float = float(os.getenv("HF_ANALYSIS_STAGE_TIMEOUT", "420"))
    TEMP_UPLOAD_DIR: str = os.getenv("TEMP_UPLOAD_DIR", str(Path(__file__).resolve().parent.parent.parent / "temp_uploads"))
    ANALYSIS_FPS: int = int(os.getenv("ANALYSIS_FPS", "1"))
    # Aynı anda çalışan video analizi sayısı (her biri GB'larca bellek kullanır) ve sırada
    # bekleyebilecek en fazla iş; fazlası 503 ile reddedilir (bkz. analysis_queue).
    ANALYSIS_MAX_CONCURRENCY: int = int(os.getenv("ANALYSIS_MAX_CONCURRENCY", "1"))
    ANALYSIS_MAX_QUEUE: int = int(os.getenv("ANALYSIS_MAX_QUEUE", "20"))
    # Kareler bu genişliğe küçültülür ve en fazla bu kadar kare tutulur: uzun videoda bellek sabit kalır.
    ANALYSIS_FRAME_WIDTH: int = int(os.getenv("ANALYSIS_FRAME_WIDTH", "640"))
    ANALYSIS_MAX_FRAMES: int = int(os.getenv("ANALYSIS_MAX_FRAMES", "300"))

    # --- LLM Mülakat Motoru ---
    MAX_INTERVIEW_QUESTIONS: int = int(os.getenv("MAX_INTERVIEW_QUESTIONS", "5"))
    LLM_REQUEST_TIMEOUT: float = float(os.getenv("LLM_REQUEST_TIMEOUT", "60"))
    # LLM_REQUEST_TIMEOUT httpx'in bağlantı/okuma (idle) timeout'udur — bir
    # "reasoning" modeli sürekli küçük reasoning_content parçaları göndermeye
    # devam ettiği sürece bu ASLA tetiklenmez (bağlantı hiç boşta kalmaz),
    # dolayısıyla tek bir model denemesi dakikalarca sürebilir. Bu ayrı ayar,
    # tek bir model denemesi için TOPLAM (duvar saati) süre sınırıdır — hem
    # streaming hem non-streaming çağrılarda kullanılır (bkz. llm_service.py).
    # Aşılırsa o deneme başarısız sayılıp sıradaki fallback modele geçilir.
    LLM_ATTEMPT_MAX_DURATION: float = float(os.getenv("LLM_ATTEMPT_MAX_DURATION", "30"))
    # Yapılandırılmış (JSON) çağrılar — mülakat değerlendirmesi, CV profili, ilan
    # gereksinimleri — daha uzun çıktı üretir. Sağlıklı modelde CV profili 7-13 sn, ön yazı 5-12 sn;
    # takılan model ise 60 sn'nin sonunda bile yanıt vermiyor (2026-12-26). Sınır kısa tutulur ki
    # takılan model kullanıcıyı bekletmeden yedeğe geçilsin.
    LLM_JSON_ATTEMPT_MAX_DURATION: float = float(os.getenv("LLM_JSON_ATTEMPT_MAX_DURATION", "30"))
    # Kurum maliyet raporu: model başına fiyat (USD / 1M token), JSON: {"model": {"input": 0.1, "output": 0.4}}.
    # Fiyatı tanımlı olmayan model için tahmini maliyet hesaplanmaz (raporda "fiyat tanımlı değil").
    LLM_PRICES_JSON: str = os.getenv("LLM_PRICES_JSON", "")
    # Bir "sonraki soru" yanıtı bu karakter sayısını aşarsa reddedilir — normal
    # bir mülakat sorusu (+ kısa değerlendirme cümlesi) birkaç yüz karakteri
    # geçmez; canlı testte gözlemlendiği üzere bazı reasoning modelleri
    # max_tokens dolduğunda iç muhakemesini (binlerce karakter, çoğunlukla
    # İngilizce) content alanına sızdırıyor — bu eşik o durumu tespit edip
    # reddeder (bkz. llm_service.py._validate_response_length).
    LLM_MAX_RESPONSE_CHARS: int = int(os.getenv("LLM_MAX_RESPONSE_CHARS", "700"))
    # Varsayılan olarak KAPALI: yanlışlıkla ücretli model çağrısı yapıp maliyet oluşmasını engeller.
    # Açmak için .env dosyasına ENABLE_PAID_MODEL_FALLBACK=true ekleyin.
    ENABLE_PAID_MODEL_FALLBACK: bool = os.getenv("ENABLE_PAID_MODEL_FALLBACK", "false").lower() == "true"
    # Devre kesici: üst üste bu kadar sağlık hatası (zaman aşımı/429/5xx/404) veren model
    # LLM_BREAKER_COOLDOWN saniye zincirin sonuna alınır; tekrarında süre ikiye katlanır.
    LLM_BREAKER_THRESHOLD: int = int(os.getenv("LLM_BREAKER_THRESHOLD", "2"))
    LLM_BREAKER_COOLDOWN: float = float(os.getenv("LLM_BREAKER_COOLDOWN", "120"))
    LLM_BREAKER_MAX_COOLDOWN: float = float(os.getenv("LLM_BREAKER_MAX_COOLDOWN", "900"))
    # Her LLM denemesi llm_usage tablosuna yazılır (sql/019); kapatmak için false.
    LLM_USAGE_PERSIST: bool = os.getenv("LLM_USAGE_PERSIST", "true").lower() == "true"
    # Kullanıcı başına istek sınırı: yapay zekâ/OCR/Whisper/video analizi yapan uç noktalar
    # (bkz. app/core/rate_limit.py). 0 = o pencere için sınır yok.
    RATE_LIMIT_AI_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_AI_PER_MINUTE", "20"))
    RATE_LIMIT_AI_PER_HOUR: int = int(os.getenv("RATE_LIMIT_AI_PER_HOUR", "200"))
    # İstemci adresi başına bütün API istekleri; bir sınıf tek adresten çıkabileceği için geniş.
    RATE_LIMIT_IP_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_IP_PER_MINUTE", "900"))
    # Kayıt ve şifre değişikliğinde HaveIBeenPwned k-anonimlik kontrolü (bkz. password_breach).
    PASSWORD_BREACH_CHECK: bool = os.getenv("PASSWORD_BREACH_CHECK", "true").lower() == "true"
    PASSWORD_BREACH_TIMEOUT: float = float(os.getenv("PASSWORD_BREACH_TIMEOUT", "3"))

    # --- Soru Bankası / RAG ---
    # Anlamsal arama yalnızca yerel modelle (local_embedding_service) yapılır: API modeli
    # nvidia/nemotron-3-embed-1b 2026-11-23'te kapatıldı.
    # Bu benzerliğin ALTINDAKİ eşleşmeler kullanılmaz, o sorular LLM'e bırakılır. Değer yerel
    # modele (e5) özgüdür; puanları dar ve yüksek bir aralıktadır. 259 soruluk bankada ölçüldü
    # (2026-12-10): etiketi tanınmayan ilgili konuların en iyi eşleşmesi 0,834-0,867, alakasız
    # konularınki (aşçılık, hukuk, roket...) en çok 0,823. Model değişirse yeniden ölçülmeli.
    QUESTION_BANK_MIN_SIMILARITY: float = float(os.getenv("QUESTION_BANK_MIN_SIMILARITY", "0.83"))
    # Exposure control: sık seçilmiş sorular benzerlik sıralamasında hafifçe
    # cezalandırılır (adjusted = similarity - PENALTY * log1p(times_served)) —
    # amaç, banka küçükken bile aynı popüler sorunun her mülakatta tekrar
    # tekrar seçilmesini engellemek (bkz. CAT sistemlerindeki "item exposure
    # control" prensibi, proje notları).
    QUESTION_BANK_EXPOSURE_PENALTY: float = float(os.getenv("QUESTION_BANK_EXPOSURE_PENALTY", "0.03"))
    # Yeniden sıralama için gerekenden fazla aday çekilir (size * bu çarpan,
    # en fazla 30) — yoksa exposure penalty'nin seçebileceği bir "ikinci en
    # iyi" aday havuzu olmaz.
    QUESTION_BANK_CANDIDATE_POOL_MULTIPLIER: int = int(os.getenv("QUESTION_BANK_CANDIDATE_POOL_MULTIPLIER", "4"))

settings = Settings()

if settings.LLM_API_KEY:
    # Anahtarın hiçbir parçası loga yazılmaz.
    logger.info("LLM API anahtarı yüklendi (base_url=%s, uzunluk=%d).", settings.LLM_BASE_URL, len(settings.LLM_API_KEY))
else:
    logger.warning("LLM_API_KEY eksik veya .env dosyası okunamadı! LLM mülakat motoru çalışmayacak.")
