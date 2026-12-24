"""Anonymous usage events sent by the page; see application.usage."""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request, Response

from api.auth import optional_user
from api.schemas.requests import UsageEventRequest
from application.usage import CLIENT_EVENTS, Tracker, visitor_id
from infrastructure import community_store, database

router = APIRouter()
tracker = Tracker(lambda rows: community_store.insert_usage_events(rows), database.now)


LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1', '[::1]'}


def local_request(request: Request) -> bool:
    """A request to or from a development server on this machine (which may use the production database)."""
    origin = urlsplit(request.headers.get('origin') or '').hostname
    return request.url.hostname in LOCAL_HOSTS or origin in LOCAL_HOSTS


def track(request: Request, user: dict | None, name: str, page: str | None = None, detail: str | None = None) -> None:
    """Record a server-side event for the visitor making `request`; never raises."""
    try:
        if local_request(request):
            return
        visitor = visitor_id(user, request.headers.get('x-guest-token'), request.headers.get('x-visitor'))
        tracker.track(visitor, name, page, detail)
    except Exception:  # analytics must never break the request it describes
        pass


@router.post('/events', status_code=204)
def usage_event(event: UsageEventRequest, request: Request, user=Depends(optional_user)):
    """Accepted with 204 whether or not the event is stored: the page has nothing to do with the answer."""
    if event.name in CLIENT_EVENTS:  # server-side events cannot be sent by the page
        track(request, user, event.name, event.page, event.detail)
    return Response(status_code=204)
