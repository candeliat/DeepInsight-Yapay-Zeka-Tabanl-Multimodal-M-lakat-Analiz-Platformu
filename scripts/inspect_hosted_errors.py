"""Inspect relevant Space warnings without exposing credentials or CV bodies."""
import re
from pathlib import Path
from huggingface_hub import HfApi
from dotenv import dotenv_values
from upload_hf_space import load_local_hf_settings

root = Path(__file__).resolve().parent.parent
local = load_local_hf_settings()
api = HfApi(token=local["HF_TOKEN"])
secrets = [local["HF_TOKEN"], *dotenv_values(root / "backend/.env").values(),
           *dotenv_values(root / "backend/.env.prod.local").values(),
           *dotenv_values(root / "backend/.env.testaccount.local").values()]
selected = []
for line in api.fetch_space_logs(local.get("HF_SPACE_ID", "candeliat/deneme"), follow=False):
    if not any(word in line.lower() for word in ("error", "warning", "traceback", "cv_analysis", "cv_profile")):
        continue
    for secret in secrets:
        if secret and len(secret) >= 6:
            line = line.replace(secret, "[REDACTED]")
    line = re.sub(r"hf_[A-Za-z0-9]+", "[REDACTED]", line)
    line = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[EMAIL]", line)
    line = re.sub(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", "[ID]", line)
    selected.append(line[:1600])
print("\n".join(selected[-35:]))
