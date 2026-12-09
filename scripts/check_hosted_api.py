"""Check public deployment boundaries without user credentials or database writes."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = "https://candeliat-deneme.hf.space"
ORIGIN = "https://deepinsight-demo.acdeliat.workers.dev"


def request(path, method="GET", headers=None):
    try:
        response = urlopen(Request(API + path, method=method, headers=headers or {}), timeout=30)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read(32768)


def main():
    checks = {}
    status, health_headers, body = request("/")
    checks["health"] = status == 200 and "application/json" in health_headers.get("Content-Type", "") and json.loads(body).get("status") == "ok"
    if not checks["health"]:
        raise SystemExit("API is not ready: health endpoint did not return the expected JSON.")
    status, headers, _ = request("/api/v1/users/me")
    checks["authentication_required"] = status in (401, 403) and "application/json" in headers.get("Content-Type", "")
    status, headers, _ = request("/api/v1/users/me", "OPTIONS", {
        "Origin": ORIGIN, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    checks["worker_cors"] = status == 200 and headers.get("Access-Control-Allow-Origin") == ORIGIN
    # HF's edge can answer OPTIONS itself, so inspect the real API response.
    status, _, body = request("/api/v1/users/me", headers={"Origin": "https://untrusted.example"})
    checks["untrusted_origin_rejected"] = status == 403 and json.loads(body).get("detail") == "Browser origin is not allowed."
    checks["schema_disabled"] = request("/openapi.json")[0] == 404
    checks["docs_disabled"] = request("/docs")[0] == 404
    status, _, body = request("/analysis/config")
    checks["analysis_authentication_required"] = status in (401, 403)
    if "--login-check" in sys.argv:
        import httpx
        from dotenv import dotenv_values
        values = dotenv_values(Path(__file__).resolve().parent.parent / "backend/.env.testaccount.local")
        with httpx.Client(timeout=60) as client:
            response = client.post(API + "/api/v1/auth/login", json={
                "email": values["TEST_EMAIL"], "password": values["TEST_PASSWORD"],
            })
            checks["test_account_login"] = response.status_code == 200
            if checks["test_account_login"]:
                token = response.json()["access_token"]
                auth = {"Authorization": "Bearer " + token}
                checks["authenticated_profile"] = client.get(API + "/api/v1/users/me", headers=auth).status_code == 200
                checks["authenticated_interviews"] = client.get(API + "/api/v1/interview/me", headers=auth).status_code == 200
    output = Path(__file__).resolve().parent.parent / ".artifacts/hosted-api-check.json"
    output.write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print(json.dumps(checks, indent=2))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
