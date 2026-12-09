"""Test the real authenticated transcription route with the synthetic demo WAV."""
import json
from pathlib import Path
import httpx
from dotenv import dotenv_values

root = Path(__file__).resolve().parent.parent
api = "https://candeliat-deneme.hf.space/api/v1"
values = dotenv_values(root / "backend/.env.testaccount.local")
with httpx.Client(timeout=300) as client:
    response = client.post(api + "/auth/login", json={
        "email": values["TEST_EMAIL"], "password": values["TEST_PASSWORD"],
    })
    if response.status_code != 200:
        raise SystemExit("Test-account login failed; no credentials logged.")
    token = response.json()["access_token"]
    with (root / ".artifacts/hf-smoke-speech.wav").open("rb") as sample:
        response = client.post(api + "/interview/transcribe",
                               headers={"Authorization": "Bearer " + token},
                               files={"file": ("synthetic-demo.wav", sample, "audio/wav")},
                               data={"language": "en"})
    report = {"status": response.status_code, "passed": False}
    if response.status_code == 200:
        transcript = response.json().get("text", "")
        report.update(transcript=transcript,
                      passed="python" in transcript.lower() and "application" in transcript.lower())
    (root / ".artifacts/hosted-audio-check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)
