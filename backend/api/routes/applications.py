"""Application tracker for signed-in users: the vacancies they applied to and how each went."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import SQLAlchemyError

from api.auth import require_user
from api.schemas.requests import JobApplicationCreate, JobApplicationUpdate
from application import job_applications
from core.logging import log_failure
from infrastructure import database

router = APIRouter()


def _unavailable(error: Exception) -> HTTPException:
    log_failure('Application tracker', error)
    return HTTPException(503, 'The application tracker is unavailable right now.')


@router.get('/applications')
def list_applications(user=Depends(require_user)):
    """The user's applications, newest change first, with counts and the skills their rejections asked for."""
    try:
        items = database.list_job_applications(user['id'])
        skills = database.latest_profile_skills(user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return {'items': items, 'summary': job_applications.summary(items, skills)}


@router.post('/applications', status_code=201)
def add_application(payload: JobApplicationCreate, response: Response, user=Depends(require_user)):
    try:
        if payload.source or payload.source_id:
            if not (payload.source and payload.source_id):
                raise HTTPException(422, 'Give both source and source_id.')
            vacancy = database.get_vacancy(payload.source, payload.source_id)
            if not vacancy:
                raise HTTPException(404, 'This vacancy is no longer listed. Add it by its title and link instead.')
            values = job_applications.from_vacancy(vacancy)
        elif payload.title and payload.title.strip():
            values = job_applications.from_entry(payload.title, payload.company, payload.url)
        else:
            raise HTTPException(422, 'Give a vacancy (source and source_id) or a title.')
        item, created = database.create_job_application(
            user['id'], {**values, 'status': payload.status, 'note': payload.note or None})
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if item is None:
        raise HTTPException(409, f'You can track up to {database.MAX_APPLICATIONS} applications. Delete old ones first.')
    if not created:
        response.status_code = 200
    return item


@router.patch('/applications/{application_id}')
def update_application(application_id: str, payload: JobApplicationUpdate, user=Depends(require_user)):
    changes = payload.model_dump(exclude_unset=True)
    if changes.get('status') is None:
        changes.pop('status', None)
    if 'note' in changes:
        changes['note'] = (changes['note'] or '').strip() or None
    try:
        item = database.update_job_application(application_id, user['id'], changes)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if item is None:
        raise HTTPException(404, 'Application not found.')
    return item


@router.delete('/applications/{application_id}')
def delete_application(application_id: str, user=Depends(require_user)):
    try:
        deleted = database.delete_job_application(application_id, user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if not deleted:
        raise HTTPException(404, 'Application not found.')
    return {'deleted': True}
