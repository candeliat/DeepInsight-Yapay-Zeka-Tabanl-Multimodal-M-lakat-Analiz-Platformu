"""Server-to-server adapter to the bounded, authenticated HF analysis Space.

Route ownership/consent checks and the existing queue run before this adapter.
No Supabase key or user JWT is sent to Hugging Face.
"""
import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings

# deploy/huggingface/probe.py ile aynı sınırlar.
MAX_UPLOAD_BYTES = 60 * 1024 * 1024
MAX_SECONDS = 600


class _OutputModel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="ignore")


class _Fillers(_OutputModel):
    total: int = Field(ge=0)
    detail: dict[str, int]


class _Pauses(_OutputModel):
    pause_count: int = Field(ge=0)


class _Emotions(_OutputModel):
    dominant: str = Field(min_length=1, max_length=32)
    distribution: dict[str, float]
    stress_pct: float = Field(ge=0, le=100)


class _Eyes(_OutputModel):
    eye_contact_pct: float = Field(ge=0, le=100)
    total_frames_analyzed: int = Field(gt=0)


class _Video(_OutputModel):
    emotions: _Emotions
    eye_contact: _Eyes


class _Analysis(_OutputModel):
    transcript: str = Field(min_length=1, max_length=30000)
    recording_seconds: float = Field(gt=0, le=MAX_SECONDS + 1)
    speech_rate_wpm: float = Field(ge=0)
    filler_words: _Fillers
    pauses: _Pauses
    video_analysis: _Video | None = None


def _wait_stage(client, name, *args):
    job = client.submit(*args, api_name=name)
    try:
        return job.result(timeout=settings.HF_ANALYSIS_STAGE_TIMEOUT)
    except TimeoutError:
        job.cancel()
        raise RuntimeError("Uzak analiz zaman aşımına uğradı; daha sonra yeniden deneyin.") from None


def analyze_recording(file_path: str, language: str = "tr") -> dict:
    path = Path(file_path)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_UPLOAD_BYTES:
        raise ValueError("Hugging Face demo kaydı en fazla 60 MiB olabilir ve boş olamaz.")
    if language not in {"tr", "en"}:
        raise ValueError("Desteklenmeyen konuşma dili.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", settings.HF_ANALYSIS_SPACE):
        raise ValueError("HF_ANALYSIS_SPACE, KULLANICI/SPACE biçiminde olmalıdır.")
    if not settings.HF_ANALYSIS_USERNAME or not settings.HF_ANALYSIS_PASSWORD:
        raise RuntimeError("Uzak analiz servisinin sunucu giriş ayarları eksik.")
    source = settings.HF_ANALYSIS_SPACE
    if settings.HF_ANALYSIS_URL:
        url = urlsplit(settings.HF_ANALYSIS_URL)
        if (url.scheme != "https" or not url.hostname or not url.hostname.endswith(".hf.space")
                or url.username or url.password or url.query or url.fragment or url.port not in {None, 443}):
            raise ValueError("HF_ANALYSIS_URL must be an HTTPS Hugging Face Space URL")
        source = settings.HF_ANALYSIS_URL
    from gradio_client import Client, handle_file

    client = None
    try:
        client = Client(source,
                        auth=(settings.HF_ANALYSIS_USERNAME, settings.HF_ANALYSIS_PASSWORD),
                        verbose=False, analytics_enabled=False, httpx_kwargs={"timeout": 60})
        _wait_stage(client, "/prepare_sample", handle_file(str(path.resolve())), language, True)
        _wait_stage(client, "/transcribe_prepared")
        result = _Analysis.model_validate(_wait_stage(client, "/finish_sample"))
        if not result.transcript.strip():
            raise ValueError("Empty transcript")
    except Exception:
        # Don't expose remote auth headers, server tracebacks or provider messages.
        raise RuntimeError("Uzak analiz tamamlanamadı. Space durumunu ve kotasını kontrol edin.") from None
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    from app.services.analytics import calculate_confidence_score
    video = result.video_analysis
    eye_contact = video.eye_contact.eye_contact_pct if video else 0.0
    stress = video.emotions.stress_pct if video else 0.0
    return {
        "confidence_pct": calculate_confidence_score(
            eye_contact, stress, result.speech_rate_wpm,
            result.filler_words.total, result.pauses.pause_count,
        ),
        "eye_contact_pct": eye_contact,
        "pause_count": result.pauses.pause_count,
        "filler_word_count": result.filler_words.total,
        "filler_words_detail": result.filler_words.detail,
        "speech_rate_wpm": result.speech_rate_wpm,
        "dominant_emotion": video.emotions.dominant if video else "unknown",
        "emotion_distribution": video.emotions.distribution if video else {},
        "transcript": result.transcript,
        "analysis_status": "completed",
    }
