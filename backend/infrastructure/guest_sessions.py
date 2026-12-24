import json
from hashlib import sha256
from threading import Lock
from time import monotonic
from core.errors import ServiceError

# shortcut: temporary guest state is process-local; use a shared TTL store before adding workers.
sessions = {}
lock = Lock()
TTL = 7200
MAX_SESSIONS = 200

def guest_owner(request):
    token = request.headers.get("x-guest-token", "")
    if len(token) < 32 or len(token) > 128 or not token.isascii() or not token.isalnum():
        raise ServiceError(401, "A guest session credential is required.")
    return sha256(token.encode()).hexdigest()

def _prune():
    for key in [key for key, value in sessions.items() if value["expires"] < monotonic()]:
        del sessions[key]

def save(session_id, owner, result):
    stored = json.dumps(result, ensure_ascii=False).encode()  # as the account's results: a copy, small and quick to make
    with lock:
        _prune()
        # Oldest first (every session lives equally long). Its page calculates the result again from the profile it
        # keeps, while refusing here would close the calculation to every new guest.
        while len(sessions) >= MAX_SESSIONS:
            del sessions[next(iter(sessions))]
        sessions[session_id] = {"owner": owner, "expires": monotonic() + TTL, "results": stored,
                                "progress": {}, "filters": {}}

def state(session_id, owner, *, progress=None, filters=None):
    with lock:
        _prune()
        value = sessions.get(session_id)
        if not value or value["owner"] != owner:
            raise ServiceError(404, "Recommendation session not found.")
        if progress is not None:
            value["progress"] = progress
        if filters is not None:
            value["filters"] = filters
        results, progress, filters = value["results"], value["progress"], value["filters"]
    return {"results": json.loads(results), "progress": progress, "filters": filters}

def forget(session_id, owner):
    with lock:
        value = sessions.get(session_id)
        if value and value["owner"] == owner:
            del sessions[session_id]
