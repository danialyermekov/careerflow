import ipaddress
import re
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
MARKET_HISTORY_LIMIT = 40
MCP_LIMIT = 120
MAX_BUCKETS = 10000
SWEEP_INTERVAL = 5.0
MAX_BUFFERED = 48 * 1024 * 1024  # request bodies held at the same time by everyone; the host has 512 MB in all
# First path segments of the routes that change something. A bucket is named after one of them, or 'other': the client
# chooses the path, so naming buckets after any segment would let one address fill the table.
WRITE_GROUPS = frozenset({
    'account', 'ai', 'api', 'applications', 'chat', 'cli', 'courses', 'events', 'feedback', 'market', 'mcp', 'parse-resume',
    'recommend', 'recommendation', 'telegram', 'vacancies', 'voice',
})
_last_sweep = 0.0
# JSON may spell characters that Postgres cannot store and UTF-8 cannot encode: \u0000 and half of a surrogate pair. Saved in
# one account, they later break queries that read everyone's rows.
_UNSTORABLE = re.compile(
    rb'(?<!\\)(?<!\\u[dD][89abAB][0-9a-fA-F]{2})(?:\\\\)*'
    rb'\\u(?:0000|[dD][89abAB][0-9a-fA-F]{2}(?!\\u[dD][c-fC-F])|[dD][c-fC-F][0-9a-fA-F]{2})')
_RAW_BODIES = frozenset({'/parse-resume', '/voice/transcribe', '/telegram/webhook'})  # files, and updates Telegram would send again


def _sweep(current: float) -> None:
    global _last_sweep
    cutoff = current - 60
    for old in [k for k, times in buckets.items() if not times or times[-1] < cutoff]:
        del buckets[old]
    _last_sweep = current


def _allowed(key, limit: int, cost: int = 1) -> bool:
    current = monotonic()
    with lock:
        if current - _last_sweep >= SWEEP_INTERVAL or current < _last_sweep:
            _sweep(current)
        # Re-inserted on every use, so the first key is the least recently used one. A full table drops it: turning
        # new addresses away instead would let whoever fills the table lock every other visitor out.
        times = buckets.pop(key, None)
        if times is None:
            times = deque()
            while len(buckets) >= MAX_BUCKETS:
                del buckets[next(iter(buckets))]
        buckets[key] = times
        cutoff = current - 60
        while times and times[0] < cutoff:
            times.popleft()
        if len(times) + cost > limit:
            return False
        times.extend([current] * cost)
        return True


def charge_mcp_batch(client: str, calls: int) -> bool:
    """A JSON-RPC batch counts as so many requests; the request itself is already counted. False: over the limit."""
    return calls <= 1 or _allowed((client, "mcp"), MCP_LIMIT, calls - 1)


def _too_many():
    return JSONResponse({"detail": "Too many requests. Try again shortly."}, 429, headers={"Retry-After": "60"})


def client_address(scope) -> str:
    """The visitor's address. Cloudflare, in front of Render, sets CF-Connecting-IP. X-Forwarded-For, which uvicorn
    reads into scope['client'], only gets addresses appended, so its first one is whatever the client sent."""
    address = (scope.get("client") or ("unknown",))[0]
    for name, value in scope.get("headers", ()):
        if name == b"cf-connecting-ip" and value.strip():
            address = value.decode("latin-1").strip()[:64]
            break
    if ":" in address:  # one IPv6 subscriber has at least a /64, and could take a new address for every request
        try:
            return str(ipaddress.IPv6Network((address.split("%")[0], 64), strict=False).network_address)
        except ValueError:
            pass
    return address


class PublicRequestLimits:
    def __init__(self, app):
        self.app = app
        self.buffered = 0  # changed only on the event loop

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        client = client_address(scope)
        # Everything after this middleware reads request.client.
        scope["client"] = (client, (scope.get("client") or ("", 0))[1])
        if scope["method"] in {"GET", "HEAD"} and path.startswith("/market/"):
            if path in {"/market/history", "/market/skills/history"} and not _allowed(
                (client, "market-history"), MARKET_HISTORY_LIMIT
            ):
                return await _too_many()(scope, receive, send)
            if not _allowed((client, "market-read"), MARKET_READ_LIMIT):
                return await _too_many()(scope, receive, send)
            return await self.app(scope, receive, send)
        if scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}:
            return await self.app(scope, receive, send)
        # Telegram delivers every chat's updates from a few addresses; the webhook checks its own secret.
        limit = (
            5 if path == "/feedback"
            else 600 if path == "/telegram/webhook"
            else MCP_LIMIT if path == "/mcp"
            else 30
        )
        segment = path.split('/')[1]
        if not _allowed((client, segment if segment in WRITE_GROUPS else 'other'), limit):
            return await _too_many()(scope, receive, send)
        maximum = 8 * 1024 * 1024 if path in {"/parse-resume", "/voice/transcribe"} else 1024 * 1024
        held = 0
        try:
            chunks = []
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                held += len(chunk)
                self.buffered += len(chunk)
                if held > maximum:
                    return await JSONResponse({"detail": "Request too large."}, 413)(scope, receive, send)
                if self.buffered > MAX_BUFFERED:
                    return await JSONResponse({"detail": "The server is busy. Try again shortly."}, 503,
                                              headers={"Retry-After": "10"})(scope, receive, send)
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break
            body = b"".join(chunks)
            chunks.clear()
            if path not in _RAW_BODIES and _UNSTORABLE.search(body):
                return await JSONResponse({"detail": "Invalid request fields."}, 422)(scope, receive, send)
            await self._deliver(body, scope, receive, send)
        finally:
            self.buffered -= held

    async def _deliver(self, body: bytes, scope, receive, send):
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        await self.app(scope, replay, send)
