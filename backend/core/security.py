from collections import deque
from threading import Lock
from time import monotonic
from starlette.responses import JSONResponse

# shortcut: limits are per process/IP; keep one worker and add edge limits before scaling.
buckets = {}
lock = Lock()
# Read-only market data (site, CLI, bot) shares one bucket per address. A CLI `compare` of every profession sends
# about 40 requests at once, so a person stays far below this; a script polling in a loop does not.
MARKET_READ_LIMIT = 240
MCP_LIMIT = 120
MAX_BUCKETS = 10000
SWEEP_INTERVAL = 5.0
_last_sweep = 0.0


def _sweep(current: float) -> None:
    global _last_sweep
    cutoff = current - 60
    for old in [k for k, times in buckets.items() if not times or times[-1] < cutoff]:
        del buckets[old]
    _last_sweep = current


def _allowed(key, limit: int) -> bool:
    current = monotonic()
    with lock:
        if current - _last_sweep >= SWEEP_INTERVAL or current < _last_sweep:
            _sweep(current)
        times = buckets.get(key)
        if times is None:
            if len(buckets) >= MAX_BUCKETS:
                _sweep(current)
                if len(buckets) >= MAX_BUCKETS:
                    return False
            times = deque()
            buckets[key] = times
        cutoff = current - 60
        while times and times[0] < cutoff:
            times.popleft()
        if len(times) >= limit:
            return False
        times.append(current)
        return True


def _too_many():
    return JSONResponse({"detail": "Too many requests. Try again shortly."}, 429, headers={"Retry-After": "60"})

class PublicRequestLimits:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        client = scope.get("client", ("unknown",))[0]
        if scope["method"] in {"GET", "HEAD"} and path.startswith("/market/"):
            if not _allowed((client, "market-read"), MARKET_READ_LIMIT):
                return await _too_many()(scope, receive, send)
            return await self.app(scope, receive, send)
        if scope["method"] not in {"POST", "PUT", "DELETE"}:
            return await self.app(scope, receive, send)
        # Telegram delivers every chat's updates from a few addresses; the webhook checks its own secret.
        limit = (
            5 if path == "/feedback"
            else 600 if path == "/telegram/webhook"
            else MCP_LIMIT if path == "/mcp"
            else 30
        )
        if not _allowed((client, path.split('/')[1]), limit):
            return await _too_many()(scope, receive, send)
        maximum = 8 * 1024 * 1024 if path in {"/parse-resume", "/voice/transcribe"} else 1024 * 1024
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > maximum:
                return await JSONResponse({"detail": "Request too large."}, 413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, replay, send)
