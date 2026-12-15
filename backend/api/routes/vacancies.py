"""Collected vacancies matched against a user's skills."""
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from api.schemas.requests import VacancyMatchRequest
from api.schemas.responses import VacancyMatchesResponse
from application.vacancy_matches import match_vacancies
from core.logging import log_failure
from infrastructure import database

router = APIRouter()
WINDOW = timedelta(days=30)


@router.post('/vacancies/matches', response_model=VacancyMatchesResponse)
def vacancy_matches(request: VacancyMatchRequest):
    try:
        rows = database.list_recent_vacancies(request.profession, request.country, database.now() - WINDOW)
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Vacancy matches', error)
        raise HTTPException(503, 'Vacancies are unavailable right now.') from None
    return {'profession': request.profession, 'days': WINDOW.days, **match_vacancies(rows, request.skills)}
