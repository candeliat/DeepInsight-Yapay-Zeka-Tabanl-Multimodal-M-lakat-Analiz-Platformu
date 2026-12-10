"""Remote analysis mapping/failure tests; no network, GPU or real database."""
import copy
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.config import settings
from app.services import analytics, hf_analysis_service as remote


PAYLOAD = {
    "transcript": "I built a web application using Python.",
    "recording_seconds": 6.4,
    "speech_rate_wpm": 140,
    "filler_words": {"total": 1, "detail": {"um": 1}},
    "pauses": {"pause_count": 2},
    "video_analysis": {
        "emotions": {"dominant": "neutral", "distribution": {"neutral": 90}, "stress_pct": 10},
        "eye_contact": {"eye_contact_pct": 75, "total_frames_analyzed": 7},
    },
}


@pytest.fixture
def setup_remote(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "HF_ANALYSIS_SPACE", "alice/demo")
    monkeypatch.setattr(settings, "HF_ANALYSIS_USERNAME", "demo")
    monkeypatch.setattr(settings, "HF_ANALYSIS_PASSWORD", "test-only-password")
    monkeypatch.setattr(settings, "HF_ANALYSIS_STAGE_TIMEOUT", 2)
    path = tmp_path / "recording.mp4"
    path.write_bytes(b"test-media")
    client = MagicMock()
    payload = copy.deepcopy(PAYLOAD)
    jobs = [MagicMock(), MagicMock(), MagicMock()]
    jobs[0].result.return_value = None
    jobs[1].result.return_value = None
    jobs[2].result.side_effect = lambda **kwargs: payload
    client.submit.side_effect = jobs
    factory = MagicMock(return_value=client)
    monkeypatch.setitem(sys.modules, "gradio_client", SimpleNamespace(
        Client=factory, handle_file=lambda path: {"path": path},
    ))
    return SimpleNamespace(path=path, client=client, jobs=jobs, factory=factory, payload=payload)


def test_uses_one_authenticated_session_for_three_steps_and_maps_existing_schema(setup_remote):
    setup = setup_remote
    result = remote.analyze_recording(str(setup.path), "en")
    setup.factory.assert_called_once()
    assert setup.factory.call_args.kwargs["auth"] == ("demo", "test-only-password")
    assert [call.kwargs["api_name"] for call in setup.client.submit.call_args_list] == [
        "/prepare_sample", "/transcribe_prepared", "/finish_sample",
    ]
    assert setup.client.submit.call_args_list[0].args[1:] == ("en", True)
    for job in setup.jobs:
        job.result.assert_called_once_with(timeout=2)
    assert result["confidence_pct"] == analytics.calculate_confidence_score(75, 10, 140, 1, 2)
    assert result["transcript"] == PAYLOAD["transcript"]
    assert result["analysis_status"] == "completed"
    assert "recording_seconds" not in result  # only existing DB columns are emitted
    setup.client.close.assert_called_once()


def test_quota_or_auth_exception_cannot_leak_provider_secrets(setup_remote):
    setup_remote.jobs[0].result.side_effect = RuntimeError("Authorization test-only-password hf_private_token")
    with pytest.raises(RuntimeError) as caught:
        remote.analyze_recording(str(setup_remote.path))
    assert "test-only-password" not in str(caught.value)
    assert "hf_private_token" not in str(caught.value)
    assert setup_remote.client.submit.call_count == 1
    setup_remote.client.close.assert_called_once()


def test_timeout_cancels_job_and_does_not_repeat_mutation(setup_remote):
    setup_remote.jobs[0].result.side_effect = TimeoutError()
    with pytest.raises(RuntimeError):
        remote.analyze_recording(str(setup_remote.path))
    setup_remote.jobs[0].cancel.assert_called_once()
    assert setup_remote.client.submit.call_count == 1


@pytest.mark.parametrize("field,value", [("recording_seconds", 700), ("speech_rate_wpm", float("nan")), ("transcript", " ")])
def test_invalid_remote_measurements_rejected(setup_remote, field, value):
    setup_remote.payload[field] = value
    with pytest.raises(RuntimeError):
        remote.analyze_recording(str(setup_remote.path))


def test_audio_only_result_does_not_invent_video_measurements(setup_remote):
    setup_remote.payload["video_analysis"] = None
    result = remote.analyze_recording(str(setup_remote.path))
    assert result["dominant_emotion"] == "unknown"
    assert result["emotion_distribution"] == {}
    assert result["eye_contact_pct"] == 0


def test_mounted_space_url_uses_same_authenticated_session(setup_remote, monkeypatch):
    monkeypatch.setattr(settings, "HF_ANALYSIS_URL", "https://alice-demo.hf.space/analysis")
    remote.analyze_recording(str(setup_remote.path))
    assert setup_remote.factory.call_args.args[0] == "https://alice-demo.hf.space/analysis"


@pytest.mark.parametrize("url", ["http://alice-demo.hf.space/analysis", "https://evil.example/analysis",
                                     "https://alice-demo.hf.space.evil.example", "https://user:pass@alice-demo.hf.space"])
def test_custom_remote_url_rejected_before_sending_credentials(setup_remote, monkeypatch, url):
    monkeypatch.setattr(settings, "HF_ANALYSIS_URL", url)
    with pytest.raises(ValueError):
        remote.analyze_recording(str(setup_remote.path))
    setup_remote.factory.assert_not_called()


def test_interactive_audio_uses_remote_whisper_and_removes_tempfile(monkeypatch):
    import asyncio
    from pathlib import Path
    from app.services.llm_service import llm_service
    monkeypatch.setattr(settings, "ANALYSIS_BACKEND", "huggingface")
    paths = []
    def analyze(path, language):
        paths.append(Path(path))
        assert paths[-1].read_bytes() == b"sample-audio"
        assert language == "en"
        return {"transcript": "Remote transcript"}
    monkeypatch.setattr(remote, "analyze_recording", analyze)
    assert asyncio.run(llm_service.transcribe_audio(b"sample-audio", "audio/wav", "en")) == "Remote transcript"
    assert len(paths) == 1 and not paths[0].exists()


def test_invalid_space_or_file_stops_before_remote_connection(setup_remote, monkeypatch):
    monkeypatch.setattr(settings, "HF_ANALYSIS_SPACE", "https://untrusted.example/space")
    with pytest.raises(ValueError):
        remote.analyze_recording(str(setup_remote.path))
    setup_remote.factory.assert_not_called()
    monkeypatch.setattr(settings, "HF_ANALYSIS_SPACE", "alice/demo")
    monkeypatch.setattr(remote, "MAX_UPLOAD_BYTES", 2)
    with pytest.raises(ValueError):
        remote.analyze_recording(str(setup_remote.path))
    setup_remote.factory.assert_not_called()


def test_existing_pipeline_stores_remote_result_once_and_cleans_upload(setup_remote, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_BACKEND", "huggingface")
    monkeypatch.setattr(analytics, "_interview_language", lambda iid: "en")
    status, save = MagicMock(), MagicMock()
    monkeypatch.setattr(analytics, "_update_analysis_status", status)
    monkeypatch.setattr(analytics, "save_analytics_to_db", save)
    monkeypatch.setattr(analytics.VideoAnalyzer, "extract_frames", MagicMock(side_effect=AssertionError("Local model must not run")))
    analytics.run_full_analysis(str(setup_remote.path), "interview-1")
    save.assert_called_once()
    assert save.call_args.args[0]["interview_id"] == "interview-1"
    assert save.call_args.args[0]["analysis_status"] == "completed"
    status.assert_called_once_with("interview-1", "processing")
    assert not setup_remote.path.exists()


def test_failed_remote_pipeline_keeps_failed_status_and_cleans_upload(setup_remote, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_BACKEND", "huggingface")
    monkeypatch.setattr(analytics, "_interview_language", lambda iid: "tr")
    status, save = MagicMock(), MagicMock()
    monkeypatch.setattr(analytics, "_update_analysis_status", status)
    monkeypatch.setattr(analytics, "save_analytics_to_db", save)
    setup_remote.jobs[0].result.side_effect = RuntimeError("hf_private_token")
    analytics.run_full_analysis(str(setup_remote.path), "interview-1")
    save.assert_not_called()
    assert status.call_args.args[1] == "failed"
    assert "hf_private_token" not in status.call_args.args[2]
    assert not setup_remote.path.exists()
