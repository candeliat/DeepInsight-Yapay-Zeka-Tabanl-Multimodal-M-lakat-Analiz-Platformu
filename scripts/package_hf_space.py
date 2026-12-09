"""Create a reviewable Space ZIP from an explicit list; no credentials or uploads.

Run from the repository root: py scripts/package_hf_space.py
"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent.parent
FILES = {
    "README.md": "deploy/huggingface/README.md",
    "app.py": "deploy/huggingface/app.py",
    "probe.py": "deploy/huggingface/probe.py",
    "zerogpu_runtime.py": "deploy/huggingface/zerogpu_runtime.py",
    "requirements.txt": "deploy/huggingface/requirements.txt",
    "packages.txt": "deploy/huggingface/packages.txt",
    "app/__init__.py": "backend/app/__init__.py",
    "app/core/config.py": "backend/app/core/config.py",
    "app/services/analytics.py": "backend/app/services/analytics.py",
    "app/services/whisper_service.py": "backend/app/services/whisper_service.py",
    "app/services/face_landmarker.task": "backend/app/services/face_landmarker.task",
}


def api_files():
    result = dict(FILES)
    result.update({
        "README.md": "deploy/huggingface-api/README.md",
        "serve.py": "deploy/huggingface-api/serve.py",
        "analysis_ui.py": "deploy/huggingface/app.py",
        "requirements.txt": "deploy/huggingface-api/requirements.txt",
        "analysis-requirements.txt": "deploy/huggingface/requirements.txt",
    })
    app_root = (ROOT / "backend/app").resolve()
    # Only application Python source, never the backend directory or .env files.
    for source in sorted(app_root.rglob("*.py")):
        if not source.resolve().is_relative_to(app_root):
            raise ValueError("Application source escapes the allowed package root")
        target = "app/" + source.relative_to(app_root).as_posix()
        result[target] = source.relative_to(ROOT).as_posix()
    return result


def package(files=None):
    files = FILES if files is None else files
    for source in files.values():
        if not (ROOT / source).is_file():
            raise FileNotFoundError(source)
    output = ROOT / ".artifacts" / "deepinsight-hf-zerogpu.zip"
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for target, source in files.items():
            archive.write(ROOT / source, target)
        # Explicit package markers; no directory scans that could collect secrets.
        for marker in ("app/core/__init__.py", "app/services/__init__.py"):
            if marker not in files:
                archive.writestr(marker, "")
    print(f"Package: {output}")
    print("Package includes only approved source and configuration files; no environment files, API keys or uploads.")


if __name__ == "__main__":
    package()
