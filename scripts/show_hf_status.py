"""Read public Space runtime status, redacting locally known secrets."""
import json
import re
from pathlib import Path
from urllib.request import urlopen
from dotenv import dotenv_values

root = Path(__file__).resolve().parent.parent
credentials = json.loads((root / ".artifacts/hf-demo-access.json").read_text())
with urlopen(f"https://huggingface.co/api/spaces/{credentials['space']}", timeout=30) as response:
    runtime = json.load(response).get("runtime", {})
error = runtime.get("errorMessage", "")
for secret in [*dotenv_values(root / "backend/.env").values(), *dotenv_values(root / "backend/.env.prod.local").values(), credentials.get("password")]:
    if secret and len(secret) >= 8:
        error = error.replace(secret, "[REDACTED]")
error = re.sub(r"hf_[A-Za-z0-9]+", "[REDACTED]", error)
print(json.dumps({"stage": runtime.get("stage"), "error": error[-18000:]}, ensure_ascii=True, indent=2))
