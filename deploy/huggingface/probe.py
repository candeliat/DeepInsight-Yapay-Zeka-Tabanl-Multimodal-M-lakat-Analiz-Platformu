"""Bounded local media preparation for the HF compatibility check.

No model downloads, database, Gradio or CUDA imports in this module.
"""
import json
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path

MAX_BYTES = 60 * 1024 * 1024
# Longer recordings are analysed up to this point instead of being rejected.
MAX_SECONDS = 600
EXTENSIONS = {".mp4", ".webm", ".mov", ".wav", ".mp3", ".m4a"}
FORMATS = {"mov", "mp4", "m4a", "3gp", "3g2", "mj2", "matroska", "webm", "wav", "mp3"}


def validate_upload(file_path, consent, language):
    if not consent:
        raise ValueError("Kendi örnek kaydınızın işlenmesini onaylayın.")
    if language not in {"tr", "en"}:
        raise ValueError("Konuşma dili tr veya en olmalıdır.")
    if not file_path:
        raise ValueError("Önce bir örnek dosya yükleyin.")
    path = Path(file_path)
    if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
        raise ValueError("MP4, WebM, MOV, WAV, MP3 veya M4A dosyası yükleyin.")
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("Dosya boş olamaz ve 60 MiB sınırını aşamaz.")
    return path


def check_metadata(metadata):
    media_format = metadata.get("format", {})
    names = set(media_format.get("format_name", "").split(","))
    if not names or not names <= FORMATS:
        raise ValueError("Desteklenmeyen dosya içeriği.")
    streams = metadata.get("streams", [])
    if not any(stream.get("codec_type") == "audio" for stream in streams):
        raise ValueError("Kayıtta ses kanalı bulunamadı.")
    return any(stream.get("codec_type") == "video" for stream in streams)


def wav_seconds(path):
    """Browser (MediaRecorder) WebM files carry no duration, so measure the decoded audio."""
    with wave.open(str(path), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def prepare_media(source, work_dir):
    source = Path(source)
    target = Path(work_dir) / ("sample" + source.suffix.lower())
    shutil.copyfile(source, target)
    process = subprocess.run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-show_format", "-show_streams", "-of", "json", str(target),
    ], capture_output=True, text=True, check=True, timeout=15)
    has_video = check_metadata(json.loads(process.stdout))
    audio = Path(work_dir) / "decoded.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-y",
        "-protocol_whitelist", "file,pipe", "-i", str(target),
        "-t", str(MAX_SECONDS), "-vn", "-ac", "1", "-ar", "16000", str(audio),
    ], capture_output=True, check=True, timeout=120)
    duration = wav_seconds(audio)
    if duration <= 0:
        raise ValueError("Kayıtta ses bulunamadı.")
    return target, audio, duration, has_video


def cpu_worker_main():
    """Run native CPU libraries outside ZeroGPU's PyTorch snapshot process."""
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--video")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    stage = "imports"
    try:
        from app.services.analytics import AudioAnalyzer, VideoAnalyzer, _convert_to_native
        video_result = None
        if args.video:
            stage = "tensorflow"
            import tensorflow as tf
            tf.config.set_visible_devices([], "GPU")
            tf.config.threading.set_intra_op_parallelism_threads(2)
            tf.config.threading.set_inter_op_parallelism_threads(1)
            stage = "frames"
            # Saniyede 1 kare, en çok 120: 6,5 dakikalık kayıtta ~4 sn'de bir, 10 dakikada ~8 sn'de bir
            # kare. 20 karede (16 sn'de bir) göz teması ve duygu birkaç anlık görüntüye dayanıyordu.
            # Kare başına ~0,35 sn CPU (2 çekirdek, 2026-12-26 ölçümü); 300 sn işçi sınırının çok altında.
            frames = VideoAnalyzer.extract_frames(args.video, fps=1, max_frames=120, max_width=640)
            try:
                stage = "deepface"
                emotions = VideoAnalyzer.analyze_emotions(frames)
                stage = "mediapipe"
                eyes = VideoAnalyzer.analyze_eye_contact(frames)
            finally:
                frames.clear()
            if not emotions["distribution"] or not eyes["total_frames_analyzed"]:
                raise ValueError("Video face checks did not return usable measurements")
            video_result = {"emotions": emotions, "eye_contact": eyes}
        stage = "librosa"
        result = {"video_result": video_result, "pauses": AudioAnalyzer.detect_pauses(args.audio)}
        result = _convert_to_native(result)
    except Exception as error:
        message = str(error)
        for name, value in os.environ.items():
            if len(value) >= 8 and any(word in name.upper() for word in ("TOKEN", "PASSWORD", "SECRET", "KEY")):
                message = message.replace(value, "[REDACTED]")
        message = re.sub(r"hf_[A-Za-z0-9]+", "[REDACTED]", message)
        result = {"error_type": type(error).__name__, "stage": stage, "message": message[:800]}
    with open(args.output, "w", encoding="utf-8") as target:
        json.dump(result, target)
    if "error_type" in result:
        raise SystemExit(1)


if __name__ == "__main__":
    cpu_worker_main()
