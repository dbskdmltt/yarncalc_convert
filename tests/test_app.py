"""Remote deployment wrapper: health check, header API key, remote file guard."""
import asyncio
import importlib
import json


def call(app, path, headers=None, method="GET"):
    sent = []
    scope = {"type": "http", "path": path, "method": method,
             "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        sent.append(m)

    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, body


def load(monkeypatch, key):
    monkeypatch.setenv("YARNCALC_API_KEY", key)
    import app
    return importlib.reload(app)


def test_health_open_and_key_required(monkeypatch):
    a = load(monkeypatch, "k1")
    s, b = call(a.app, "/health")
    assert s == 200 and json.loads(b)["auth"] is True
    assert call(a.app, "/mcp", method="POST")[0] == 401
    assert call(a.app, "/mcp", {"X-API-Key": "wrong"}, "POST")[0] == 401


def test_remote_mode_blocks_file_path():
    import server
    server.REMOTE = True
    try:
        d = json.loads(server.tool_parse_grid(file_path="/etc/passwd"))
        assert d["ok"] is False and "원격" in d["error"]
    finally:
        server.REMOTE = False
