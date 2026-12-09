"""Check deployed SSR pages and assets without credentials or database writes."""
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

origin = "https://deepinsight-demo.acdeliat.workers.dev"
checks = {}
def fetch(url):
    return urlopen(Request(url, headers={"User-Agent": "DeepInsightDeploymentCheck/1.0"}), timeout=30)


for path in ("/login", "/dashboard", "/gizlilik"):
    with fetch(origin + path) as response:
        html = response.read().decode("utf-8")
        checks[path] = {"status": response.status, "path": urlsplit(response.url).path}
        assert response.status == 200 and "<html" in html
    if path == "/dashboard":
        assert checks[path]["path"] == "/login"
    if path == "/login":
        assert 'type="email"' in html and 'type="password"' in html
        assets = re.findall(r'(?:src|href)="([^"?]+\.(?:js|css))"', html)
        for asset in list(dict.fromkeys(assets))[:3]:
            if not asset.startswith("/"):
                continue
            with fetch(origin + asset) as response:
                assert response.status == 200
checks["assets"] = "passed"
output = Path(__file__).resolve().parent.parent / ".artifacts/hosted-frontend-check.json"
output.write_text(json.dumps(checks, indent=2), encoding="utf-8")
print(json.dumps(checks, indent=2))
