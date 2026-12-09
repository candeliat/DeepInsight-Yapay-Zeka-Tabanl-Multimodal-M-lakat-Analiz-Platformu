"""Upload the explicit analysis package to an existing ZeroGPU Space.

Run locally: uv run --with huggingface_hub scripts/upload_hf_space.py
Credentials are entered locally, never embedded in source or the ZIP.
"""
import getpass
import hashlib
import json
import os
import re
import secrets
import tempfile
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from package_hf_space import FILES, ROOT, api_files, package


class SetupError(ValueError):
    """Only our fixed, credential-free messages may be shown to the user."""


def load_local_hf_settings(root=None):
    """Read literal HF settings only; never execute or interpolate env content."""
    path = (ROOT if root is None else Path(root)) / ".env.huggingface.local"
    result = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if separator and key in {"HF_TOKEN", "HF_SPACE_ID"}:
                if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                    value = value[1:-1]
                result[key] = value
    return result


def error_message(error):
    if isinstance(error, SetupError):
        return str(error)
    response = getattr(error, "response", None)
    code = getattr(response, "status_code", None)
    if code == 400:
        return "Hugging Face istegi HTTP 400 ile reddetti. Token degeri/hesap dogrulamasi veya ag/proxy kaynakli olabilir. Token'in tam gizli degerini kopyaladiginizi kontrol edin; bu mesaj tek basina nedeni kanitlamaz."
    if code == 401:
        return "Hugging Face token reddedildi. Gecerli hf_ token'ini yerel gizli girise yapistirin."
    if code == 403:
        return "Bu token'in Space veya secrets yazma izni yok. Hedef Space icin write iznini kontrol edin."
    if code == 404:
        return "Space bulunamadi veya token bu Space'e erisemiyor. Space adresini kontrol edin."
    return f"Islem tamamlanamadi ({type(error).__name__}). Son asama .artifacts/hf-upload-status.json dosyasinda."


def validate_token(token):
    token = token.strip()
    if not re.fullmatch(r"hf_[A-Za-z0-9]{20,}", token):
        raise SetupError("Token bicimi gecersiz. Token adini degil, Copy ile alinan hf_ ile baslayan tam gizli degeri yapistirin. Basina/sonuna tirnak eklemeyin.")
    return token


def record_failure(error):
    path = ROOT / ".artifacts" / "hf-upload-status.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        state["result"] = "failed"
        state["message"] = error_message(error)
        code = getattr(getattr(error, "response", None), "status_code", None)
        if isinstance(code, int):
            state["http_status"] = code
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass


def record_status(repo_id, stage, message=None):
    directory = ROOT / ".artifacts"
    directory.mkdir(exist_ok=True)
    status = {"space": repo_id, "stage": stage}
    if message:
        status["message"] = message
    (directory / "hf-upload-status.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
    print(f"Asama: {stage}", flush=True)


def parse_space(value):
    value = value.strip().rstrip("/")
    if value.startswith("https://"):
        url = urlsplit(value)
        if url.hostname != "huggingface.co" or url.query or url.fragment:
            raise SetupError("Space adresi https://huggingface.co/spaces/KULLANICI/SPACE biciminde olmali.")
        parts = url.path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "spaces":
            raise SetupError("Files/Settings adresi yerine Space ana adresini girin: https://huggingface.co/spaces/KULLANICI/SPACE")
        value = "/".join(parts[1:])
    parts = value.split("/")
    if len(parts) != 2 or any(not p or p in {".", ".."} or not all(c.isalnum() or c in "-_." for c in p) for p in parts):
        raise SetupError("Space adresi veya KULLANICI/SPACE girin. Bu alana hf_ token'i girilmez.")
    return value


def source_fingerprint():
    digest = hashlib.sha256()
    for source in sorted(FILES.values()):
        digest.update(source.encode())
        digest.update((ROOT / source).read_bytes())
    return digest.hexdigest()


def upload_sources(api, repo_id):
    package(files=FILES)
    expected = set(FILES) | {"app/core/__init__.py", "app/services/__init__.py"}
    with tempfile.TemporaryDirectory(prefix="deepinsight-space-") as folder:
        with ZipFile(ROOT / ".artifacts" / "deepinsight-hf-zerogpu.zip") as archive:
            if set(archive.namelist()) != expected:
                raise SetupError("Pakette beklenmeyen dosya var; yukleme durduruldu.")
            archive.extractall(folder)
        record_status(repo_id, "files_upload")
        api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=folder,
                          commit_message="Update DeepInsight ZeroGPU analysis compatibility check")
    record_status(repo_id, "uploaded")


def watch_space(api, repo_id, token, demo_password, fingerprint, sensitive_values=()):
    print("Takip acik: Kaynak duzeltmeleri otomatik yuklenir. Token loglara veya kaynak paketine eklenmez. Ctrl+C ile durdurun.", flush=True)
    previous_stage = None
    while True:
        try:
            updated = source_fingerprint()
            if updated != fingerprint:
                upload_sources(api, repo_id)
                fingerprint = updated
            runtime = api.get_space_runtime(repo_id)
            error = str(runtime.raw.get("errorMessage", ""))
            for secret in (token, demo_password, *sensitive_values):
                if secret and len(secret) >= 8:
                    error = error.replace(secret, "[REDACTED]")
            error = re.sub(r"hf_[A-Za-z0-9]+", "[REDACTED]", error)
            state = {"space": repo_id, "stage": runtime.stage,
                     "hardware": runtime.requested_hardware or runtime.hardware,
                     "error": error[-12000:], "checked_at": time.time()}
            (ROOT / ".artifacts" / "hf-remote-status.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
            if runtime.stage != previous_stage:
                print(f"Space: {runtime.stage}", flush=True)
                previous_stage = runtime.stage
        except Exception as error:
            record_failure(error)
            print(error_message(error), flush=True)
        time.sleep(15)


def main():
    from huggingface_hub import HfApi, get_token
    global FILES
    api_mode = "--api" in sys.argv[1:]
    if api_mode:
        FILES = api_files()
    local_settings = load_local_hf_settings()

    previous = ROOT / ".artifacts" / "hf-upload-status.json"
    default_space = ""
    if previous.is_file():
        try:
            default_space = parse_space(json.loads(previous.read_text(encoding="utf-8")).get("space", ""))
        except (ValueError, OSError):
            pass
    configured_space = os.getenv("HF_SPACE_ID") or local_settings.get("HF_SPACE_ID")
    repo_id = parse_space(configured_space or input(f"Space URL or OWNER/NAME [{default_space}]: ") or default_space)
    record_status(repo_id, "token_entry")
    token = os.getenv("HF_TOKEN") or local_settings.get("HF_TOKEN") or get_token() or getpass.getpass("Hugging Face write token (hidden): ").strip()
    if not token:
        raise SetupError("Token bos birakildi. hf_ token'ini gizli giris alanina yapistirin.")
    token = validate_token(token)
    record_status(repo_id, "authentication")
    # Always send the supplied secret to the official Hub, not an HF_ENDPOINT override.
    api = HfApi(endpoint="https://huggingface.co", token=token)
    account = api.whoami()
    print(f"Authenticated account: {account['name']}")
    record_status(repo_id, "hardware_check")
    runtime = api.get_space_runtime(repo_id)
    hardware = runtime.requested_hardware or runtime.hardware
    if hardware != "zero-a10g":
        if hardware == "cpu-basic":
            raise SetupError("Space CPU Basic secili. Settings > Hardware bolumunden ZeroGPU secin; CPU Basic Free ayni secenek degil. Ucret istenirse devam etmeyin.")
        raise SetupError("Space donanimi ZeroGPU olarak dogrulanamadi. Settings > Hardware secimini kontrol edin; ucretli donanim secmeyin.")

    # Preserve the same generated login for retries. Never place it in the upload folder.
    credentials_path = ROOT / ".artifacts" / "hf-demo-access.json"
    credentials = {}
    if credentials_path.is_file():
        credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
    if credentials.get("space") != repo_id:
        credentials = {"space": repo_id, "username": "deepinsight-demo", "password": secrets.token_urlsafe(24)}

    server_secrets = {"DEMO_USERNAME": credentials["username"], "DEMO_PASSWORD": credentials["password"]}
    if api_mode:
        from dotenv import dotenv_values
        if "--worker-origin" not in sys.argv or sys.argv.index("--worker-origin") + 1 >= len(sys.argv):
            raise SetupError("API profilinde --worker-origin HTTPS_WORKER_ADRESI gereklidir.")
        worker_origin = sys.argv[sys.argv.index("--worker-origin") + 1].rstrip("/")
        origin = urlsplit(worker_origin)
        if origin.scheme != "https" or not origin.hostname or origin.username or origin.password or origin.path or origin.query or origin.fragment:
            raise SetupError("Worker origin gecersiz; yalnizca HTTPS origin girin.")
        # Canlı yayın canlı veritabanına bağlanmalı: yerel backend/.env test
        # projesini gösterebilir, canlı ayarlar varsa .env.prod.local'dan okunur.
        prod_env = ROOT / "backend/.env.prod.local"
        values = dotenv_values(prod_env if prod_env.exists() else ROOT / "backend/.env")
        for name in ("SUPABASE_URL", "SUPABASE_KEY", "LLM_API_KEY", "LLM_BASE_URL"):
            value = os.environ.get(name) or values.get(name)
            if value:
                server_secrets[name] = value
        missing = [name for name in ("SUPABASE_URL", "SUPABASE_KEY", "LLM_API_KEY") if not server_secrets.get(name)]
        if missing:
            raise SetupError("Backend gizli ayarlari eksik: " + ", ".join(missing))
        hf_origin = f"https://{repo_id.replace('/', '-')}.hf.space"
        server_secrets.update({
            "HF_TOKEN": token,
            "APP_ENV": "staging", "CORS_ORIGINS": f"{worker_origin},{hf_origin}",
            "PASSWORD_RESET_REDIRECT": worker_origin + "/reset-password",
            "ANALYSIS_BACKEND": "huggingface", "HF_ANALYSIS_SPACE": repo_id,
            "HF_ANALYSIS_URL": hf_origin + "/analysis",
            "HF_ANALYSIS_USERNAME": credentials["username"], "HF_ANALYSIS_PASSWORD": credentials["password"],
            "TEMP_UPLOAD_DIR": "/tmp/deepinsight-uploads", "EMBEDDING_DEVICE": "cpu",
            "ANALYSIS_MAX_CONCURRENCY": "1", "ENABLE_PAID_MODEL_FALLBACK": "false",
        })
        credentials["api_path"] = "/analysis"

    record_status(repo_id, "packaging")
    credentials_path.parent.mkdir(exist_ok=True)
    credentials_path.write_text(json.dumps(credentials, indent=2), encoding="utf-8")
    # Capture before upload so a concurrent local edit is sent on the next watch tick.
    fingerprint = source_fingerprint()
    record_status(repo_id, "secrets_upload")
    for key, value in server_secrets.items():
        api.add_space_secret(repo_id, key=key, value=value)
    upload_sources(api, repo_id)
    print(f"Uploaded: https://huggingface.co/spaces/{repo_id}")
    print(f"Demo login is saved locally in {credentials_path}; do not share that file.")
    print("Wait for the Space build, then test with your own short recording.")
    if "--watch" in sys.argv[1:]:
        watch_space(api, repo_id, token, credentials["password"], fingerprint, tuple(server_secrets.values()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Cancelled.")
        raise SystemExit(130)
    except Exception as error:
        # Library exception strings can contain request details. Show only our
        # fixed input messages or a safe HTTP category, never arbitrary error text.
        record_failure(error)
        print(error_message(error))
        raise SystemExit(1)
