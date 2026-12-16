"""Anonymous usage events sent by the page; see application.usage."""
from fastapi import APIRouter, Depends, Request, Response

from api.auth import optional_user
from api.schemas.requests import UsageEventRequest
from application.usage import CLIENT_EVENTS, Tracker, visitor_id
from infrastructure import database

router = APIRouter()
tracker = Tracker(lambda rows: database.insert_usage_events(rows), database.now)


def track(request: Request, user: dict | None, name: str, page: str | None = None, detail: str | None = None) -> None:
    """Record a server-side event for the visitor making `request`; never raises."""
    try:
        tracker.track(visitor_id(user, request.headers.get('x-guest-token')), name, page, detail)
    except Exception:  # analytics must never break the request it describes
        pass


@router.post('/events', status_code=204)
def usage_event(event: UsageEventRequest, request: Request, user=Depends(optional_user)):
    """Accepted with 204 whether or not the event is stored: the page has nothing to do with the answer."""
    if event.name in CLIENT_EVENTS:  # server-side events cannot be sent by the page
        track(request, user, event.name, event.page, event.detail)
    return Response(status_code=204)
