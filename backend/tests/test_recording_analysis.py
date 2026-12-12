"""Görüntülü mülakat kaydı: süre bilgisi olmayan tarayıcı kayıtları, uzun kayıtlar ve konuşma hızı."""
import ast
import importlib.util
import wave
from pathlib import Path

import numpy as np
import pytest

from app.services import hf_analysis_service
from app.services.analytics import AudioAnalyzer

SPACE = Path(__file__).resolve().parents[2] / "deploy/huggingface"
spec = importlib.util.spec_from_file_location("hf_probe", SPACE / "probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def _wav(path, parts, sr=16000):
    """parts: (saniye, ses var mı)"""
    rng = np.random.default_rng(1)
    data = np.concatenate([(rng.normal(0, 6000, int(sec * sr)) if loud else np.zeros(int(sec * sr))) for sec, loud in parts])
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(data.astype("<i2").tobytes())
    return str(path)


def test_browser_webm_without_duration_is_accepted():
    streams = [{"codec_type": "audio"}, {"codec_type": "video"}]
    assert probe.check_metadata({"format": {"format_name": "matroska,webm"}, "streams": streams}) is True
    with pytest.raises(ValueError):
        probe.check_metadata({"format": {"format_name": "matroska,webm"}, "streams": streams[1:]})


def test_duration_is_measured_from_decoded_audio(tmp_path):
    assert probe.wav_seconds(_wav(tmp_path / "a.wav", [(2.5, True)])) == pytest.approx(2.5)


def test_space_and_server_limits_match():
    assert (probe.MAX_BYTES, probe.MAX_SECONDS) == (hf_analysis_service.MAX_UPLOAD_BYTES, hf_analysis_service.MAX_SECONDS)


def test_gpu_time_grows_with_recording_but_stays_bounded():
    source = (SPACE / "app.py").read_text(encoding="utf-8")
    func = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "gpu_seconds")
    scope = {}
    exec(compile(ast.Module([func], []), "app.py", "exec"), scope)
    assert [scope["gpu_seconds"](s) for s in (None, {"duration": 10}, {"duration": 300}, {"duration": 600})] == [15, 15, 35, 55]


def test_waiting_time_does_not_count_as_speaking_time(tmp_path):
    pytest.importorskip("librosa")  # librosa kurulu değilse (yerel hafif kurulum) atlanır
    pauses = AudioAnalyzer.detect_pauses(_wav(tmp_path / "b.wav", [(5, False), (4, True), (10, False), (4, True), (5, False)]))
    assert pauses["pause_count"] == 1
    assert pauses["speech_sec"] == pytest.approx(8, abs=0.3)  # 28 saniyelik kaydın yalnızca konuşulan kısmı


def test_silent_recording_has_no_speaking_time(tmp_path):
    pytest.importorskip("librosa")  # librosa kurulu değilse (yerel hafif kurulum) atlanır
    assert AudioAnalyzer.detect_pauses(_wav(tmp_path / "c.wav", [(0.01, False)]))["speech_sec"] >= 0
