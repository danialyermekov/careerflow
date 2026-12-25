"""Saved vacancy searches for signed-in users: CRUD, new-vacancy badges and seen tracking."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from api.auth import require_user
from api.routes import vacancies as market_routes
from api.schemas.requests import SavedSearchCreate, SavedSearchUpdate
from application.profession_names import resolve_profession
from core.logging import log_failure
from infrastructure import database, search_store

router = APIRouter()


def _unavailable(error: Exception) -> HTTPException:
    log_failure('Saved searches', error)
    return HTTPException(503, 'Saved searches are unavailable right now.')


def _format_search(row: dict, open_count: int, new_count: int) -> dict:
    return {
        'id': row['id'],
        'name': row['name'],
        'filters': row['filters'],
        'notify_telegram': row['notify_telegram'],
        'last_seen_at': row['last_seen_at'].isoformat() if row.get('last_seen_at') else None,
        'last_notified_at': row['last_notified_at'].isoformat() if row.get('last_notified_at') else None,
        'created_at': row['created_at'].isoformat() if row.get('created_at') else None,
        'open': open_count,
        'new': new_count,
    }


def _market(filters: dict | None):
    country = str((filters or {}).get('country') or 'KZ').upper()
    return market_routes._postings(country if country in market_routes.MARKETS else 'KZ')


def _seen_at(filters: dict | None) -> datetime:
    """How far the person has seen the list: up to the collection it is from, not to this minute. While a night's vacancies
    arrive, the site still shows the old ones, and the new ones are dated a few minutes back."""
    now = database.now()
    try:
        return min(now, _market(filters).collected_at() or now)
    except (SQLAlchemyError, RuntimeError):  # the market cannot be read: the search is still saved or marked
        return now


def _count(row: dict) -> tuple[int, int]:
    """Open and new postings of a saved search, in the market it was saved in (Kazakhstan's for older ones)."""
    filters = row['filters'] or {}
    return _market(filters).count_saved_search(filters, row['last_seen_at'])


@router.get('/account/searches')
def list_searches(user=Depends(require_user)):
    """The signed-in user's saved searches with live open & new-since-last-seen counts from cached postings."""
    try:
        rows = search_store.list_saved_searches(user['id'])
        items = []
        for row in rows:
            open_count, new_count = _count(row)
            items.append(_format_search(row, open_count, new_count))
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return {'items': items, 'limit': search_store.MAX_SAVED_SEARCHES}


@router.post('/account/searches', status_code=201)
def create_search(payload: SavedSearchCreate, user=Depends(require_user)):
    filters = payload.filters.model_dump(mode='json', exclude_none=True, exclude_defaults=True)
    try:
        if filters.get('profession'):
            filters['profession'] = resolve_profession(filters['profession'])
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    try:
        row, err = search_store.create_saved_search(
            user['id'], payload.name, filters, notify_telegram=payload.notify_telegram, seen_at=_seen_at(filters),
        )
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if err == 'limit':
        raise HTTPException(409, f'You can save up to {search_store.MAX_SAVED_SEARCHES} searches. Delete an old one first.')
    if err == 'duplicate':
        raise HTTPException(409, 'A saved search with this name already exists.')
    if row is None:
        raise HTTPException(500, 'Could not save search.')
    try:
        open_count, new_count = _count(row)
    except (SQLAlchemyError, RuntimeError):
        open_count, new_count = 0, 0
    return _format_search(row, open_count, new_count)


@router.patch('/account/searches/{search_id}')
def update_search(search_id: str, payload: SavedSearchUpdate, user=Depends(require_user)):
    changes = payload.model_dump(exclude_unset=True)
    if changes.get('name') is None:
        changes.pop('name', None)
    if changes.get('notify_telegram') is None:
        changes.pop('notify_telegram', None)
    try:
        row, err = search_store.update_saved_search(search_id, user['id'], changes)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if err == 'not_found' or row is None:
        raise HTTPException(404, 'Saved search not found.')
    if err == 'duplicate':
        raise HTTPException(409, 'A saved search with this name already exists.')
    try:
        open_count, new_count = _count(row)
    except (SQLAlchemyError, RuntimeError):
        open_count, new_count = 0, 0
    return _format_search(row, open_count, new_count)


@router.delete('/account/searches/{search_id}')
def delete_search(search_id: str, user=Depends(require_user)):
    try:
        deleted = search_store.delete_saved_search(search_id, user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if not deleted:
        raise HTTPException(404, 'Saved search not found.')
    return {'deleted': True}


@router.post('/account/searches/{search_id}/seen')
def mark_search_seen(search_id: str, user=Depends(require_user)):
    try:
        search = search_store.get_saved_search(search_id, user['id'])
        row = search and search_store.mark_saved_search_seen(search_id, user['id'], _seen_at(search['filters']))
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if row is None:
        raise HTTPException(404, 'Saved search not found.')
    try:
        open_count, new_count = _count(row)
    except (SQLAlchemyError, RuntimeError):
        open_count, new_count = 0, 0
    return _format_search(row, open_count, new_count)
