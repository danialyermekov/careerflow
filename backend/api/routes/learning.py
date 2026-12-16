"""Learning plans with free materials and practical tasks; see application.learning."""
from typing import Literal

from fastapi import APIRouter, HTTPException

from application.learning import available_skills, localized_plan

router = APIRouter()


@router.get('/learning-plans')
def learning_skills():
    return {'skills': available_skills()}


@router.get('/learning-plans/{skill}')
def learning_plan(skill: str, lang: Literal['en', 'ru', 'kk'] = 'en'):
    plan = localized_plan(skill, lang)
    if plan is None:
        raise HTTPException(404, 'There is no learning plan for this skill yet.')
    return plan
