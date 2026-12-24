"""Application tracker for signed-in users: the vacancies they applied to and how each went."""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import SQLAlchemyError

from api.auth import require_user
from api.schemas.requests import JobApplicationCreate, JobApplicationUpdate, VacancyImport
from application import job_applications, vacancy_import
from core.logging import log_failure
from core.settings import get_settings
from infrastructure import account_store, application_store, market_store, web_page

router = APIRouter()


def _unavailable(error: Exception) -> HTTPException:
    log_failure('Application tracker', error)
    return HTTPException(503, 'The application tracker is unavailable right now.')


@router.get('/applications')
def list_applications(user=Depends(require_user)):
    """The user's applications, newest change first, with counts and the skills their rejections asked for."""
    try:
        items = application_store.list_job_applications(user['id'])
        skills = account_store.latest_profile_skills(user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return {'items': items, 'summary': job_applications.summary(items, skills)}


def _with_summary(body: dict, user: dict) -> dict:
    """A change's answer with the new summary, so the page does not load every application again to refresh it."""
    try:
        outcomes, skills = application_store.list_application_outcomes(user['id']), account_store.latest_profile_skills(user['id'])
    except (SQLAlchemyError, RuntimeError) as error:  # the change itself is saved
        log_failure('Application summary', error)
        return body
    return {**body, 'summary': job_applications.summary(outcomes, skills)}


def hh_vacancy(vacancy_id: str) -> dict | None:
    """An hh.kz posting from hh's API, or None without the token or when hh does not give it."""
    settings = get_settings()
    token = settings.hh_access_token.get_secret_value()
    if not token or not settings.hh_contact_email:
        return None
    try:
        response = httpx.get(f'https://api.hh.ru/vacancies/{vacancy_id}', params={'host': 'hh.kz'}, timeout=8,
                             headers={'Authorization': f'Bearer {token}',
                                      'HH-User-Agent': f'CareerFlow/1.0 ({settings.hh_contact_email})'})
    except httpx.HTTPError:
        return None
    return response.json() if response.status_code == 200 else None


@router.post('/applications/import')
def import_vacancy(payload: VacancyImport, user=Depends(require_user)):
    """What the vacancy at the link says, for the user to check before adding it; nothing is saved."""
    try:
        found = vacancy_import.read(payload.url, stored=market_store.find_vacancy, hh=hh_vacancy, page=web_page.fetch)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if not found or not found['title']:
        raise HTTPException(422, 'Could not read a vacancy at this link. Fill in its title yourself.')
    return found


@router.post('/applications', status_code=201)
def add_application(payload: JobApplicationCreate, response: Response, user=Depends(require_user)):
    try:
        if payload.source or payload.source_id:
            if not (payload.source and payload.source_id):
                raise HTTPException(422, 'Give both source and source_id.')
            vacancy = market_store.get_vacancy(payload.source, payload.source_id)
            if not vacancy:
                raise HTTPException(404, 'This vacancy is no longer listed. Add it by its title and link instead.')
            description = (payload.description or '').strip() or (vacancy.get('description') or '').strip() or None
            if description is None and vacancy.get('url'):
                found = vacancy_import.read(vacancy['url'], stored=lambda *_: vacancy, hh=hh_vacancy, page=web_page.fetch)
                description = (found or {}).get('description') or None
            values = {**job_applications.from_vacancy(vacancy), 'published_at': vacancy.get('published_at'),
                      'description': description}
        elif payload.title and payload.title.strip():
            values = {**job_applications.from_entry(payload.title, payload.company, payload.url, payload.description,
                                                    payload.skills or ()), 'published_at': payload.published_at}
        else:
            raise HTTPException(422, 'Give a vacancy (source and source_id) or a title.')
        item, created = application_store.create_job_application(
            user['id'], {**values, 'status': payload.status, 'note': payload.note or None})
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if item is None:
        raise HTTPException(409, f'You can track up to {application_store.MAX_APPLICATIONS} applications. Delete old ones first.')
    if not created:
        response.status_code = 200
    return _with_summary(item, user)


@router.patch('/applications/{application_id}')
def update_application(application_id: str, payload: JobApplicationUpdate, user=Depends(require_user)):
    changes = payload.model_dump(exclude_unset=True)
    if changes.get('status') is None:
        changes.pop('status', None)
    if 'note' in changes:
        changes['note'] = (changes['note'] or '').strip() or None
    if 'note_was' in changes:
        changes['note_was'] = (changes['note_was'] or '').strip() or None
    try:
        item = application_store.update_job_application(application_id, user['id'], changes)
    except application_store.NoteChanged:
        raise HTTPException(409, 'The note was changed elsewhere since you opened it.') from None
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if item is None:
        raise HTTPException(404, 'Application not found.')
    return _with_summary(item, user)


@router.delete('/applications/{application_id}')
def delete_application(application_id: str, user=Depends(require_user)):
    try:
        deleted = application_store.delete_job_application(application_id, user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if not deleted:
        raise HTTPException(404, 'Application not found.')
    return _with_summary({'deleted': True}, user)
