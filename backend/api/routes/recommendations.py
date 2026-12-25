from time import perf_counter
from urllib.parse import unquote

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError

from api.auth import optional_user, require_user
from api.dependencies import get_course_finder, get_recommendation_service
from api.routes.usage import track
from api.schemas.requests import (
    CourseFilterPreferencesRequest, CourseFilterRequest, LearningPathRequest, ProgressImpactRequest, RoadmapProgressRequest,
    StudentProfile,
)
from api.schemas.responses import (
    CoursesResponse, DeletedResponse, FiltersResponse, HistoryResponse, LearningPathResponse, ProgressImpactResponse,
    ProgressResponse, RecommendationResponse, RecommendationStateResponse, ResumeResponse,
)
from application.recommendations import RecommendationService
from application.skill_pages import resolve_skill
from core.errors import ServiceError
from core.logging import format_server_timing, log_failure, log_recommend_timing
from infrastructure import account_store, content_store, guest_sessions

router = APIRouter()
# One file at a time: a large one takes over 100 MB while it is read, and the host has 512. The others wait outside
# the thread pool that serves the pages.
resume_reader = CapacityLimiter(1)


@router.post('/parse-resume', response_model=ResumeResponse)
async def parse_resume(request: Request):
    filename = unquote(request.headers.get('x-filename', 'resume'))
    content = await request.body()
    if not content:
        raise HTTPException(400, 'Empty resume file.')
    try:
        from infrastructure.resume_parser import UnreadableResume, extract_text_from_upload, parse_resume_text
        # Reading a PDF takes up to seconds of processor time: off the event loop, so the site keeps answering.
        parsed = await to_thread.run_sync(lambda: parse_resume_text(extract_text_from_upload(filename, content)),
                                          limiter=resume_reader)
        return {'filename': filename, **parsed}
    except UnreadableResume:
        raise HTTPException(400, 'Could not read this file. Upload a PDF, DOCX or TXT resume.') from None
    except RuntimeError:
        raise HTTPException(503, 'Resume parsing is unavailable.') from None
    except Exception as error:
        log_failure('Resume parsing', error)
        raise HTTPException(400, 'Could not parse this resume.') from None


@router.post('/recommend', response_model=RecommendationResponse, response_model_exclude_unset=True)
def recommend(profile: StudentProfile, request: Request, response: Response, user=Depends(optional_user),
              service: RecommendationService = Depends(get_recommendation_service)):
    t_total = perf_counter()
    guest = guest_sessions.guest_owner(request) if user is None else None
    try:
        profile_data = profile.model_dump()
        if hasattr(service, 'recommend_timed'):
            result, timings = service.recommend_timed(profile_data)
        else:
            t_recommend = perf_counter()
            result = service.recommend(profile_data)
            timings = {'warmup': 0.0, 'market': 0.0, 'ranking': (perf_counter() - t_recommend) * 1000.0, 'courses': 0.0}
        result['persistent'] = user is not None
        t_save = perf_counter()
        if user is None:
            guest_sessions.save(result['session_id'], guest, result)
        else:
            account_store.save_recommendation_session(
                session_id=result['session_id'], user_id=user['id'], profile=profile_data,
                result_payload=result,
            )
        timings['save'] = (perf_counter() - t_save) * 1000.0
        timings['total'] = (perf_counter() - t_total) * 1000.0
        response.headers['Server-Timing'] = format_server_timing(timings)
        log_recommend_timing(timings, persistent=result['persistent'])
        demo = request.headers.get('x-demo-session') == 'true'
        track(request, user, 'demo_opened' if demo else 'recommendation', detail=result['top_profession'])
        return result
    except (HTTPException, SQLAlchemyError, ServiceError):
        raise
    except Exception as error:
        log_failure('Recommendation generation', error)
        raise HTTPException(500, 'Could not generate a recommendation.') from None


@router.post('/courses/filter', response_model=CoursesResponse, response_model_exclude_unset=True)
def filter_courses(payload: CourseFilterRequest, courses=Depends(get_course_finder)):
    from infrastructure.ml.course_finder import course_matches_filters
    # A person asks for "Power BI" or "Go" (`careerflow courses`): the catalog and the stored courses know "powerbi" and "go".
    names = {skill: resolve_skill(skill) or skill for skill in payload.skills_gaps}
    by_name = courses.update_courses_by_filters(skills_gaps=list(dict.fromkeys(names.values())), lang=payload.lang, filters=payload.filters)
    if not payload.filters.get('price_types'):  # the plan itself offers no paid courses: a filter by language must not bring them in
        by_name = {name: [course for course in items or [] if course.get('price_type') != 'paid'] for name, items in by_name.items()}
    # The weekly free-course refresh stores one free course per skill; keep it whenever it passes the filters.
    stored = content_store.get_skill_courses([*names, *names.values()], payload.lang) or {}
    found = {}
    for skill, name in names.items():
        free = [course for course in stored.get(skill) or stored.get(name) or [] if course.get('price_type') == 'free'
                and course_matches_filters(course, payload.filters or {})]
        found[skill] = free or by_name.get(name) or []
    return {'courses_by_skills': found}


@router.post('/recommendation/progress-impact', response_model=ProgressImpactResponse)
def recommendation_progress_impact(
    payload: ProgressImpactRequest,
    service: RecommendationService = Depends(get_recommendation_service),
):
    try:
        return service.evaluate_progress(
            profession=payload.profession,
            skills=payload.skills,
            done_skills=payload.done_skills,
            country=payload.country,
        )
    except (HTTPException, ServiceError):
        raise
    except Exception as error:
        log_failure('Progress impact evaluation', error)
        raise HTTPException(500, 'Could not recalculate progress impact.') from None


@router.post('/recommendation/learning-path', response_model=LearningPathResponse)
def recommendation_learning_path(
    payload: LearningPathRequest,
    service: RecommendationService = Depends(get_recommendation_service),
):
    try:
        return service.learning_path(payload.profession, payload.skills, lang=payload.lang, country=payload.country)
    except (HTTPException, ServiceError):
        raise
    except Exception as error:
        log_failure('Learning path', error)
        raise HTTPException(500, 'Could not build the learning path.') from None


@router.get('/recommendation/history', response_model=HistoryResponse, response_model_exclude_unset=True)
def recommendation_history(limit: int = Query(12, ge=1, le=100), user=Depends(require_user)):
    return {'items': account_store.list_recommendation_history(user_id=user['id'], limit=limit)}


@router.delete('/recommendation/history', response_model=DeletedResponse)
def clear_recommendation_history(user=Depends(require_user)):
    return account_store.delete_recommendation_history(user_id=user['id'])


@router.delete('/recommendation/history/{session_id}', response_model=DeletedResponse)
def delete_recommendation_session(session_id: str, user=Depends(require_user)):
    if not account_store.delete_recommendation_session(session_id=session_id, user_id=user['id']):
        raise HTTPException(404, 'Recommendation session not found.')
    return {'deleted': True}


@router.get('/recommendation/{session_id}/state', response_model=RecommendationStateResponse, response_model_exclude_unset=True)
def recommendation_state(session_id: str, request: Request, user=Depends(optional_user)):
    if user is None:
        return guest_sessions.state(session_id, guest_sessions.guest_owner(request))
    state = account_store.get_recommendation_state(session_id=session_id, user_id=user['id'])
    if state is None:
        raise HTTPException(404, 'Recommendation session not found.')
    return state


@router.post('/recommendation/{session_id}/claim', response_model=RecommendationStateResponse, response_model_exclude_unset=True)
def claim_guest_recommendation(session_id: str, request: Request, user=Depends(require_user)):
    """Move a result calculated before signing in, with its progress and filters, from the guest store to the account."""
    guest = guest_sessions.guest_owner(request)
    state = guest_sessions.state(session_id, guest)
    result, progress, filters = {**state['results'], 'persistent': True}, state['progress'], state['filters']
    account_store.save_recommendation_session(
        session_id=session_id, user_id=user['id'], profile=result['_formData'], result_payload=result,
    )
    if progress:
        saved = RoadmapProgressRequest.model_validate(progress)
        progress = account_store.update_recommendation_progress(
            session_id=session_id, user_id=user['id'], done_skills=saved.doneSkills, category_order=saved.categoryOrder,
            skill_orders=saved.skillOrders, selected_profession=saved.selectedProfession,
            plan={key: getattr(saved, key) for key in account_store.PLAN_DEFAULTS},
        )['progress']
    if filters:
        account_store.save_course_filter_preferences(session_id=session_id, user_id=user['id'], filters=filters)
    guest_sessions.forget(session_id, guest)
    return {'results': result, 'progress': progress, 'filters': filters}


@router.put('/recommendation/{session_id}/progress', response_model=ProgressResponse, response_model_exclude_unset=True)
def save_roadmap_progress(session_id: str, request: RoadmapProgressRequest,
                         http_request: Request, user=Depends(optional_user)):
    if user is None:
        guest_sessions.state(session_id, guest_sessions.guest_owner(http_request), progress=request.model_dump())
        return {'saved': True, 'persistent': False, 'progress': request.model_dump()}
    saved = account_store.update_recommendation_progress(
        session_id=session_id, user_id=user['id'], done_skills=request.doneSkills,
        category_order=request.categoryOrder, skill_orders=request.skillOrders,
        selected_profession=request.selectedProfession,
        plan={key: getattr(request, key) for key in account_store.PLAN_DEFAULTS if key in request.model_fields_set},
    )
    if not saved.get('saved'):
        raise HTTPException(404, 'Recommendation session not found.')
    return saved


@router.put('/recommendation/{session_id}/course-filters', response_model=FiltersResponse, response_model_exclude_unset=True)
def save_course_filters(session_id: str, request: CourseFilterPreferencesRequest,
                        http_request: Request, user=Depends(optional_user)):
    if user is None:
        guest_sessions.state(session_id, guest_sessions.guest_owner(http_request), filters=request.filters)
        return {'saved': True, 'persistent': False, 'filters': request.filters}
    saved = account_store.save_course_filter_preferences(session_id=session_id, user_id=user['id'], filters=request.filters)
    if not saved.get('saved'):
        raise HTTPException(404, 'Recommendation session not found.')
    return saved
