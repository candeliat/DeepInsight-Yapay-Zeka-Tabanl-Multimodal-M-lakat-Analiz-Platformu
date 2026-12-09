"""Deployment policy, kept independent of database and model initialization."""
from urllib.parse import urlsplit


def deployment_policy(environment: str, origins: str, reset_redirect: str):
    environment = environment.strip().lower()
    if environment not in {"development", "staging", "production"}:
        raise ValueError("APP_ENV must be development, staging or production")
    allowed = [value.strip() for value in origins.split(",") if value.strip()]
    if not allowed:
        raise ValueError("CORS_ORIGINS must contain explicit web origins")
    for origin in allowed:
        parsed = urlsplit(origin)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.path
                or parsed.query or parsed.fragment or "*" in origin):
            raise ValueError("CORS_ORIGINS must contain explicit http(s) origins without paths")
        if environment != "development" and parsed.scheme != "https":
            raise ValueError("Staging and production CORS origins must use HTTPS")
    if environment != "development":
        redirect = urlsplit(reset_redirect)
        if (redirect.scheme != "https" or not redirect.hostname
                or redirect.username or redirect.password):
            raise ValueError("Staging and production password reset redirect must use HTTPS")
        if f"{redirect.scheme}://{redirect.netloc}" not in allowed:
            raise ValueError("Password reset redirect must belong to an allowed web origin")
    return allowed, environment == "development"
