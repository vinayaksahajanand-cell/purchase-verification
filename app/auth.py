import secrets

from fastapi import Security
from fastapi.security import APIKeyHeader

from app.config import get_settings
from app.errors import ApiError

api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Server-to-server key. Never put it in frontend or mobile code.",
)


def require_api_key(key: str | None = Security(api_key_header)) -> None:
    expected = get_settings().service_api_key.get_secret_value()
    # compare_digest takes the same time however much of the key is right.
    if key is None or not secrets.compare_digest(key.encode(), expected.encode()):
        raise ApiError(401, "UNAUTHORIZED", "A valid API key is required.")
