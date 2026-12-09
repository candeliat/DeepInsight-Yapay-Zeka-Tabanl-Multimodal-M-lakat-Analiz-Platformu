"""Exercise the deployed diagnostic API without logging any credentials.

uv run --with gradio_client scripts/check_hf_analysis.py [--sample PATH] [--language en]
Only pass recordings you authorize uploading to the selected Hugging Face Space.
"""
import argparse
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.request import urlopen
from upload_hf_space import load_local_hf_settings

ROOT = Path(__file__).resolve().parent.parent


def main():
    from gradio_client import Client, handle_file

    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=Path)
    parser.add_argument("--language", choices=["tr", "en"], default="en")
    parser.add_argument("--gpu-probe", action="store_true")
    args = parser.parse_args()
    credentials = json.loads((ROOT / ".artifacts/hf-demo-access.json").read_text())
    deadline = time.monotonic() + 300
    previous_stage = None
    while True:
        with urlopen(f"https://huggingface.co/api/spaces/{credentials['space']}", timeout=30) as response:
            stage = json.load(response).get("runtime", {}).get("stage")
        if stage != previous_stage:
            print(f"Space: {stage}", flush=True)
            previous_stage = stage
        if stage == "RUNNING":
            sources_match = True
            # Do not run inference against an old container while the auto
            # uploader is still about to send a local fix.
            sources = {name: ROOT / "deploy/huggingface" / name
                       for name in ("app.py", "probe.py", "packages.txt", "requirements.txt")}
            if credentials.get("api_path"):
                sources["requirements.txt"] = ROOT / "deploy/huggingface-api/requirements.txt"
                sources["serve.py"] = ROOT / "deploy/huggingface-api/serve.py"
            for name, local_source in sources.items():
                with urlopen(f"https://huggingface.co/spaces/{credentials['space']}/resolve/main/{name}", timeout=30) as source:
                    remote_hash = hashlib.sha256(source.read()).digest()
                if remote_hash != hashlib.sha256(local_source.read_bytes()).digest():
                    sources_match = False
                    break
            if sources_match:
                break
        if stage in {"RUNTIME_ERROR", "BUILD_ERROR", "CONFIG_ERROR", "PAUSED"}:
            raise RuntimeError("Space is not healthy")
        if time.monotonic() > deadline:
            raise TimeoutError("Space did not become ready within five minutes")
        time.sleep(5)
    source = credentials["space"]
    if credentials.get("api_path"):
        source = f"https://{credentials['space'].replace('/', '-')}.hf.space{credentials['api_path']}"
    local_token = load_local_hf_settings().get("HF_TOKEN") or None
    client = Client(source, token=local_token, auth=(credentials["username"], credentials["password"]),
                    verbose=False, analytics_enabled=False, httpx_kwargs={"timeout": 60})
    endpoints = client.view_api(return_format="dict", print_info=False)
    print("API endpoints:", ", ".join(endpoints.get("named_endpoints", {})), flush=True)
    if args.gpu_probe:
        print(json.dumps(client.predict(api_name="/check_gpu")), flush=True)
    if args.sample:
        if "/prepare_sample" not in endpoints.get("named_endpoints", {}):
            raise RuntimeError("The updated three-stage API is not deployed yet")
        if not args.sample.is_file():
            raise FileNotFoundError("Sample does not exist")
        print("Preparing media on CPU...", flush=True)
        client.predict(handle_file(str(args.sample.resolve())), args.language, True, api_name="/prepare_sample")
        print("Submitting short Whisper GPU job...", flush=True)
        job = client.submit(api_name="/transcribe_prepared")
        deadline = time.monotonic() + 300
        last_status = None
        while not job.done():
            status = job.status()
            if status.code != last_status:
                print(f"Job: {status.code}", flush=True)
                last_status = status.code
            if time.monotonic() > deadline:
                job.cancel()
                raise TimeoutError("Remote check exceeded five minutes")
            time.sleep(3)
        job.result()
        result = client.predict(api_name="/finish_sample")
        output = ROOT / ".artifacts/hf-analysis-result.json"
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Response/auth exceptions may carry cookies or request context.
        message = f"Remote check failed ({type(error).__name__}); inspect redacted Space status/logs."
        if type(error).__name__ == "AppError":
            # AppError contains the same user-visible Gradio error shown in the UI.
            message = str(error)
            credentials = json.loads((ROOT / ".artifacts/hf-demo-access.json").read_text())
            for secret in (credentials["username"], credentials["password"]):
                message = message.replace(secret, "[REDACTED]")
            message = re.sub(r"hf_[A-Za-z0-9]+", "[REDACTED]", message)
        print(message, flush=True)
        (ROOT / ".artifacts/hf-analysis-error.json").write_text(
            json.dumps({"type": type(error).__name__, "message": message}, ensure_ascii=False), encoding="utf-8",
        )
        raise SystemExit(1)
