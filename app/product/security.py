"""Same-origin protection for cookie-authenticated consumer mutations."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import Settings

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class TrustedOriginMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, settings: Settings) -> None:
        super().__init__(app)
        self.enabled = settings.app_env.strip().lower() not in {"local", "dev", "test"}
        self.trusted_origins = {
            normalized
            for origin in settings.trusted_origins.split(",")
            if (normalized := normalize_origin(origin))
        }

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if not self._requires_check(request):
            return await call_next(request)

        origin = normalize_origin(request.headers.get("origin", ""))
        request_origin = normalize_origin(str(request.base_url))
        allowed = {*self.trusted_origins, request_origin}
        if not origin or origin not in allowed:
            return JSONResponse(
                status_code=403,
                content={"detail": "Request origin is not allowed"},
            )
        return await call_next(request)

    def _requires_check(self, request: Request) -> bool:
        return (
            self.enabled
            and request.method.upper() in UNSAFE_METHODS
            and request.url.path.startswith("/api/v1/")
        )


def normalize_origin(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    parsed = urlsplit(value.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
