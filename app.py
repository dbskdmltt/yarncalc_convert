"""Public HTTPS deployment entry point (Kakao builder → remote MCP).

Builder requirements (Q&A, 2026-12-01): Streamable HTTP + public HTTPS + no auth or header API key.

    uvicorn app:app --host 0.0.0.0 --port $PORT

Environment variables
    YARNCALC_API_KEY   if set, every /mcp request must send header  X-API-Key: <key>
                       (Authorization: Bearer <key> is also accepted). Unset = no auth.
    YARNCALC_PUBLIC_HOST  optional, e.g. yarncalc.onrender.com — restricts the Host header.
HTTPS itself is terminated by the hosting platform (Render / Railway / Cloud Run ...).
"""
from __future__ import annotations

import hmac
import os

os.environ.setdefault("YARNCALC_REMOTE", "1")  # disables file_path before server.py registers tools

from starlette.responses import JSONResponse  # noqa: E402

try:
    from mcp.server.transport_security import TransportSecuritySettings
except ImportError:  # very old SDKs
    TransportSecuritySettings = None

from server import mcp  # noqa: E402

API_KEY = os.environ.get("YARNCALC_API_KEY", "").strip()
PUBLIC_HOST = os.environ.get("YARNCALC_PUBLIC_HOST", "").strip()

_security = None
if TransportSecuritySettings is not None:
    _security = (TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=[PUBLIC_HOST])
                 if PUBLIC_HOST else TransportSecuritySettings(enable_dns_rebinding_protection=False))

_mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,   # no session state: any instance can answer, restarts lose nothing
    json_response=True,    # plain JSON body instead of an SSE stream — simplest for gateways
    transport_security=_security,
    host="0.0.0.0",
)


class ApiKeyAndHealth:
    """ASGI wrapper: GET /health (no auth) + optional header API key on everything else."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"] in ("/health", "/"):
            return await JSONResponse({"ok": True, "service": "yarncalc", "auth": bool(API_KEY)})(scope, receive, send)
        if API_KEY:
            h = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
            given = h.get("x-api-key", "")
            if not given and h.get("authorization", "").lower().startswith("bearer "):
                given = h["authorization"][7:].strip()
            if not hmac.compare_digest(given, API_KEY):
                return await JSONResponse({"error": "invalid or missing API key"}, status_code=401)(scope, receive, send)
        return await self.app(scope, receive, send)


app = ApiKeyAndHealth(_mcp_app)
