"""Collected vacancies matched against a user's skills, and the daily history of the market."""
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import ProgrammingError, SQLAlchemyError

from api.schemas.requests import MarketVacancyMatchRequest, VacancyMatchRequest, parse_exclude_terms
from api.auth import require_user
from api.schemas.responses import MarketResponse, VacancyMatchesResponse, WeeklySummaryResponse
from application import seo_summary
from application.city_pages import MARKET_OF_CITY, cities_overview, city_days, city_overview, resolve_page_city
from application.course_lookup import free_courses
from application.data_version import DataVersion
from application.junior_market import junior_market
from application.market_analytics import MarketAnalytics
from application.market_history import MarketHistory, segment
from application.market_vacancies import MarketVacancies
from application.profession_names import resolve_profession
from application.profession_pages import languages_overview, professions_overview, salaries_by_level, salary_summary
from application.salary_page import salaries_overview
from application.skill_pages import resolve_skill, skill_overview, skills_overview
from application.vacancy_matches import known_skills, match_vacancies, unrecognized_skills
from application.weekly_summary import weekly_summary
from core.logging import log_failure
from domain.postings import MARKETS as MARKET_CODES, day_start, eligibility_values, market_day
from infrastructure import account_store, database, market_store
from ingestion.classify import SKILL_PATTERNS
from ingestion.history import places_by_day

router = APIRouter()
WINDOW = timedelta(days=30)
COUNTRY = 'KZ'  # the default market; account pages, matches, SEO pages and Telegram stay on it


def _open_by_place(since: date, today: date) -> list[dict]:
    """The stored daily counts by place, or, before the collector has written any, counts of the stored postings."""
    stored = market_store.list_open_by_place(since)
    if stored:
        return stored
    postings = market_store.list_place_postings(MARKET_CODES)
    latest = max((market_day(row['last_seen_at']) for row in postings), default=today)
    return [point for point in places_by_day(postings, min(latest, today)) if point['day'] >= since]


def _market(country: str) -> tuple[MarketHistory, MarketVacancies]:
    version = DataVersion(lambda: market_store.market_data_version(country))
    history = MarketHistory(
        lambda profession, since: market_store.list_market(country, profession, since),
        lambda: market_day(database.now()),
        load_postings=lambda since: market_store.list_market_postings(country, day_start(since)),
        country=country,
        load_sources=lambda: {source: market_day(seen) for source, seen in market_store.list_source_first_seen(country).items()},
        load_places=_open_by_place if country == COUNTRY else None,
        load_segment=lambda profession, segment, since: _segment_days(country, profession, segment, since),
        version=version)
    postings = MarketVacancies(
        lambda profession: market_store.list_recent_vacancies(profession, country, database.now() - WINDOW),
        country,
        now=database.now,
        version=version)
    return history, postings


MARKETS = {country: _market(country) for country in MARKET_CODES}
market_history, market_vacancies = MARKETS[COUNTRY]


def _segment_days(country: str, profession: str | None, segment: str, since: date) -> list[dict]:
    try:
        return market_store.list_segment_days(country, profession, segment, since)
    except ProgrammingError:  # the table is not migrated yet: the view shows its reconstructed days
        return []


def _build_analytics(country: str) -> MarketAnalytics:
    version = DataVersion(lambda: market_store.market_data_version(country))
    return MarketAnalytics(
        country,
        today=lambda: market_day(database.now()),
        load_salary_daily=lambda prof, lvl, since, cur: market_store.list_salary_daily(country, prof, lvl, since, cur),
        load_breakdown_daily=lambda dim, prof, since: market_store.list_market_breakdown_daily(country, dim, prof, since),
        load_metrics_daily=lambda prof, since: market_store.list_profession_metrics_daily(country, prof, since),
        load_company_weekly=lambda since_week: market_store.list_company_weekly(country, since_week),
        load_postings=lambda: market_store.list_analytics_postings(country),
        load_open_days=lambda prof, since: market_store.list_open_days(country, prof, since),
        load_sources=lambda: {source: market_day(seen) for source, seen in market_store.list_source_first_seen(country).items()},
        version=version,
    )


MARKET_ANALYTICS = {country: _build_analytics(country) for country in MARKET_CODES}
market_analytics = MARKET_ANALYTICS[COUNTRY]


def _analytics(country: str) -> MarketAnalytics:
    return market_analytics if country == COUNTRY else MARKET_ANALYTICS[country]


def _history(country: str) -> MarketHistory:
    # Kazakhstan's is read through the module name, so it can be replaced as a whole (tests do).
    return market_history if country == COUNTRY else MARKETS[country][0]


def _postings(country: str) -> MarketVacancies:
    return market_vacancies if country == COUNTRY else MARKETS[country][1]


def open_postings(profession: str | None, country: str) -> list:
    """The profession's open postings, from the list the market pages keep in memory."""
    return _postings(country).open_postings(profession)


def thin_pages() -> frozenset[str]:
    """Pages with too few postings today for a search result. Empty when the postings cannot be read."""
    try:
        return frozenset().union(*(_postings(country).cached_view('thin_pages', lambda rows, market=country: seo_summary.thin_pages(rows, market))
                                   for country in MARKETS))
    except (SQLAlchemyError, RuntimeError, OSError):
        return frozenset()


def _junior_summary(country: str, experience: str | None) -> dict:
    return _postings(country).cached_view(
        ('juniors', experience),
        lambda rows: junior_market(rows, country, include_one_to_three=(experience == '1-3')),
    )


def _professions(country: str) -> list[dict]:
    return _postings(country).cached_view('professions', lambda rows: professions_overview(rows, country=country))


def _languages(country: str) -> list[dict]:
    return _postings(country).cached_view('languages', lambda rows: languages_overview(rows, country))


def warm_up_markets() -> None:
    """Build what the market pages open with, so the first visitor does not wait for a market to be read."""
    for country in MARKETS:
        history, postings = _history(country), _postings(country)
        for build in (lambda: history.get(None, 30), lambda: history.skills_history(None, 30, limit=15),
                      lambda: postings.companies(limit=30), lambda: _junior_summary(country, None),
                      lambda: _professions(country), lambda: _languages(country)):
            try:
                build()
            except (SQLAlchemyError, RuntimeError) as error:
                log_failure('Market warm-up', error)
    for country in MARKETS:  # after what every page needs: this reads all postings of a market
        try:
            _history(country).warm_up_filters()
        except (SQLAlchemyError, RuntimeError) as error:
            log_failure('Market filters warm-up', error)


def _known_profession(raw: str | None) -> str | None:
    try:
        return resolve_profession(raw)
    except ValueError as error:
        raise HTTPException(404, str(error)) from None


def market_profession(profession: str | None = Query(None, min_length=1, max_length=100,
                                                     description='A profession: its name, slug or short alias, in any case.')) -> str | None:
    return _known_profession(profession)


def required_profession(profession: str = Query(..., min_length=1, max_length=100)) -> str:
    name = _known_profession(profession)
    if name is None:
        raise HTTPException(422, 'Give a profession.')
    return name


def market_skill(skill: str | None = Query(None, min_length=1, max_length=60,
                                           description='A skill: its name, slug or synonym, in any case.')) -> str | None:
    name = resolve_skill(skill) if skill else None
    if skill and name is None:
        raise HTTPException(404, f'Unknown skill: {skill}')
    return name


def required_skill(skill: str = Query(..., min_length=1, max_length=60)) -> str:
    name = market_skill(skill)
    if name is None:
        raise HTTPException(422, 'Give a skill.')
    return name


def market_country(country: str = Query(COUNTRY, pattern=r'^(?i:kz|ru)$',
                                        description="The market: Kazakhstan's (KZ, default) or Russia's (RU).")) -> str:
    return country.upper()


def _check_eligibility(eligibility: str | None, country: str) -> None:
    if eligibility and eligibility not in eligibility_values(country):
        raise HTTPException(422, f'eligibility {eligibility} is not one of the {country} market')


@router.post('/vacancies/matches', response_model=VacancyMatchesResponse)
def vacancy_matches(request: VacancyMatchRequest):
    profession = _known_profession(request.profession)
    try:
        rows = open_postings(profession, request.country)
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Vacancy matches', error)
        raise HTTPException(503, 'Vacancies are unavailable right now.') from None
    return {'profession': profession, 'days': WINDOW.days, **match_vacancies(rows, request.skills, request.country)}


@router.get('/account/weekly', response_model=WeeklySummaryResponse, response_model_exclude_unset=True)
def account_weekly(user=Depends(require_user)):
    """New vacancies this week that fit the signed-in user's latest result; `profile: false` when there is none."""
    try:
        profile = account_store.latest_profile(user['id'])
        if profile is None:
            return {'profile': False}
        rows = open_postings(profile['profession'], profile['country'])
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Weekly summary', error)
        raise HTTPException(503, 'Vacancies are unavailable right now.') from None
    return {'profile': True, 'country': profile['country'],
            **weekly_summary(rows, profile['profession'], profile['skills'], profile['country'])}


LevelFilter = Literal['junior', 'junior-1-3', 'middle', 'senior', 'lead']
WorkFormatFilter = Literal['office', 'hybrid', 'remote']
EligibilityFilter = Literal['kz', 'ru', 'worldwide', 'kz_listed', 'ru_listed']
VacancySort = Literal['newest', 'salary']
BreakdownDimension = Literal['level', 'experience', 'work_format', 'eligibility', 'city', 'source']


@router.get('/market/history', response_model=MarketResponse)
def market(profession: str | None = Depends(market_profession), days: int = Query(30, ge=7, le=30),
           place: Literal['country', 'remote'] | None = None,
           level: LevelFilter | None = None, country: str = Depends(market_country)):
    """Open vacancies a resident of Kazakhstan can apply to, per day, profession and skill.

    `place` keeps postings located in Kazakhstan (`country`) or only remote ones; `level` filters by seniority
    (`junior`, `junior-1-3`, `middle`, `senior`, `lead`)."""
    try:
        return {'country': country, 'profession': profession, 'place': place, 'level': level,
                **_history(country).get(profession, days, place, level)}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market history', error)
        raise HTTPException(503, 'Market data is unavailable right now.') from None


@router.get('/market/skills/history')
def market_skills_history(
    profession: str | None = Depends(market_profession),
    days: int = Query(30, ge=7, le=90),
    place: Literal['country', 'remote'] | None = None,
    level: LevelFilter | None = None,
    skills: str | None = Query(None, max_length=200),
    limit: int = Query(10, ge=1, le=20),
    country: str = Depends(market_country),
):
    """Daily open vacancy counts and shares per skill over `days`, with optional place and level filters."""
    try:
        requested = tuple(
            s.strip().lower() for s in (skills or '').split(',') if s.strip()
        )[:20]
        return {
            'country': country,
            'profession': profession,
            'place': place,
            'level': level,
            **_history(country).skills_history(
                profession, days, skills_filter=requested, limit=limit, place=place, level=level,
            ),
        }
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market skills history', error)
        raise HTTPException(503, 'Skill history is unavailable right now.') from None


@router.get('/market/vacancies')
def market_postings(profession: str | None = Depends(market_profession),
                    place: Literal['country', 'remote'] | None = None,
                    level: LevelFilter | None = None,
                    city: str | None = Query(None, max_length=60),
                    work_format: WorkFormatFilter | None = None,
                    eligibility: EligibilityFilter | None = None,
                    fresh_days: int | None = Query(None, ge=1, le=30),
                    published_after: datetime | None = Query(None),
                    q: str | None = Query(None, max_length=100),
                    exclude: str | None = Query(None, max_length=200),
                    has_salary: bool = False,
                    min_salary: int | None = Query(None, ge=1, le=100_000_000),
                    source: Literal['hh', 'freehire', 'himalayas', 'remoteok'] | None = None,
                    skill: str | None = Depends(market_skill),
                    sort: VacancySort = 'newest',
                    new_since: datetime | None = Query(None),
                    only_new: bool = Query(False, description='Only the postings first seen after new_since'),
                    offset: int = Query(0, ge=0, le=10000), limit: int = Query(20, ge=1, le=50),
                    country: str = Depends(market_country)):
    """The open postings counted on the market page, newest first, with links to the originals."""
    _check_eligibility(eligibility, country)
    if exclude is not None:
        try:
            parse_exclude_terms(exclude)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    try:
        return _postings(country).get(
            profession, place, level, offset, limit,
            q=q, has_salary=has_salary, source=source,
            city=city, work_format=work_format, published_after=published_after,
            eligibility_filter=eligibility, fresh_days=fresh_days,
            exclude=exclude, min_salary=min_salary, sort=sort, new_since=new_since, only_new=only_new, skill=skill,
        )
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market vacancies', error)
        raise HTTPException(503, 'Vacancies are unavailable right now.') from None


@router.post('/market/vacancies/match')
def market_postings_match(request: MarketVacancyMatchRequest):
    """Open market postings matched against a user's skills, with exact/one/almost bucket counts and filters."""
    profession = _known_profession(request.profession)
    tried = known_skills(request.unlocked_by) - known_skills([s for s in request.skills if s not in request.unlocked_by])
    try:
        matched = _postings(request.country).match(
            request.skills, profession, request.place, request.level,
            request.offset, request.limit, q=request.q, has_salary=request.has_salary,
            source=request.source, bucket=request.bucket,
            city=request.city, work_format=request.work_format, published_after=request.published_after,
            eligibility_filter=request.eligibility, fresh_days=request.fresh_days,
            exclude=request.exclude, min_salary=request.min_salary,
            sort=request.sort, missing_max=request.missing_max, new_since=request.new_since, only_new=request.only_new,
            unlocked_by=tried if request.unlocked_by else None, skill=request.skill,
        )
        return {**matched, 'unrecognized_skills': unrecognized_skills(request.skills)}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market vacancies match', error)
        raise HTTPException(503, 'Vacancies are unavailable right now.') from None


@router.get('/market/companies')
def market_companies(
    profession: str | None = Depends(market_profession),
    place: Literal['country', 'remote'] | None = None,
    level: LevelFilter | None = None,
    city: str | None = Query(None, max_length=60),
    work_format: WorkFormatFilter | None = None,
    source: Literal['hh', 'freehire', 'himalayas', 'remoteok'] | None = None,
    eligibility: EligibilityFilter | None = None,
    skill: str | None = Depends(market_skill),
    limit: int = Query(20, ge=1, le=50),
    country: str = Depends(market_country),
):
    """Top hiring companies over open postings matching the market filters."""
    _check_eligibility(eligibility, country)
    try:
        items = _postings(country).companies(
            profession=profession, place=place, level=level,
            city=city, work_format=work_format, source=source,
            eligibility_filter=eligibility, limit=limit, skill=skill,
        )
        total = _postings(country).get(
            profession, place, level, 0, 1, city=city, work_format=work_format, source=source,
            eligibility_filter=eligibility, skill=skill,
        )['total']
        return {'country': country, 'total': total, 'items': items}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market companies', error)
        raise HTTPException(503, 'Companies data is unavailable right now.') from None


@router.get('/market/professions')
def market_professions(country: str = Depends(market_country)):
    """Per-profession summary over the cached open-now postings: open count, salary median, junior share, top skills.
    `languages` holds the same for developers of one language, counted inside their professions."""
    try:
        return {'country': country, 'items': _professions(country), 'languages': _languages(country)}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market professions', error)
        raise HTTPException(503, 'Professions data is unavailable right now.') from None


@router.get('/market/skills')
def market_skills(country: str = Depends(market_country)):
    """The skills with a page of their own on the site and how many open postings ask for each."""
    try:
        return {'country': country, 'updated': _postings(country).updated(None),
                **_postings(country).cached_view('skills', skills_overview)}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market skills', error)
        raise HTTPException(503, 'Skills data is unavailable right now.') from None


@router.get('/market/skill')
def market_skill_page(name: str = Depends(required_skill), country: str = Depends(market_country)):
    """One skill on the market: the open postings that ask for it by profession, level and salary, the skills asked for along
    with it, and its daily count over 30 days."""
    try:
        postings = _postings(country)
        overview = postings.cached_view(('skill', name), lambda rows: skill_overview(rows, name, country))
        # All skills at once: one kept answer serves every skill's page.
        history = _history(country).skills_history(None, 30, skills_filter=tuple(sorted(SKILL_PATTERNS)))
        days = next((row for row in history['skills'] if row['skill'] == name), None)
        return {'country': country, 'updated': postings.updated(None), **overview, 'history': None if days is None else {
            'counted_since': history['counted_since'], 'compared_from': history['compared_from'], 'change': days['change'],
            'notes': history['notes'],
            'series': [{'day': day, 'open': count, 'share': share, 'reconstructed': rebuilt} for day, count, share, rebuilt
                       in zip(history['dates'], days['series'], days['shares'], history['reconstructed'], strict=True)]}}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market skill', error)
        raise HTTPException(503, 'Skill data is unavailable right now.') from None


@router.get('/market/skill/courses')
def market_skill_courses(name: str = Depends(required_skill), lang: Literal['en', 'ru', 'kk'] = 'en'):
    """Up to three free courses for one skill; none while the table cannot be read, since the page does without them."""
    return {'skill': name, 'items': free_courses(name, lang)}


@router.get('/market/cities')
def market_cities(country: str = Depends(market_country)):
    """The cities with a page of their own on the site and how many of the country's open postings are in each."""
    try:
        postings = _postings(country)
        return {'country': country, 'updated': postings.updated(None),
                **postings.cached_view('cities', lambda rows: cities_overview(rows, country))}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market cities', error)
        raise HTTPException(503, 'City data is unavailable right now.') from None


@router.get('/market/city')
def market_city_page(city: str = Query(..., min_length=1, max_length=60, description='A city by its name or slug; its country follows from it.')):
    """One city: its open postings by profession, skill, work format, level and salary, and its daily count over 30 days."""
    slug = resolve_page_city(city)
    if slug is None:
        raise HTTPException(404, f'Unknown city: {city}')
    country = MARKET_OF_CITY[slug]
    try:
        postings = _postings(country)
        overview = postings.cached_view(('city', slug), lambda rows: city_overview(rows, slug))
        history = _analytics(country).breakdown_history(dimension='city', days=30)
        return {'country': country, 'updated': postings.updated(None), **overview, 'history': city_days(history, slug)}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market city', error)
        raise HTTPException(503, 'City data is unavailable right now.') from None


@router.get('/market/juniors')
def market_juniors(experience: Literal['1-3'] | None = None, country: str = Depends(market_country)):
    """Open vacancies a junior in Kazakhstan can apply to: by profession, skill, salary and employer."""
    try:
        summary = _junior_summary(country, experience)
        return {'country': country, 'experience_filter': experience, **summary}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Junior market', error)
        raise HTTPException(503, 'Market data is unavailable right now.') from None


@router.get('/market/salaries')
def market_salaries(
    profession: str = Depends(required_profession),
    place: Literal['country', 'remote'] | None = None,
    level: LevelFilter | None = None,
    country: str = Depends(market_country),
):
    """Monthly salaries stated in a profession's open postings, per currency with enough postings to summarise, and
    the same of every level when no level is asked for."""
    try:
        postings = _postings(country)
        rows = postings.open_postings(profession)
        if place or level:
            rows = segment(rows, country, profession, place, level)
        return {'country': country, 'profession': profession, 'place': place, 'level': level,
                'updated': postings.updated(profession), **salary_summary(rows),
                'levels': [] if level else salaries_by_level(rows)}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market salaries', error)
        raise HTTPException(503, 'Salaries are unavailable right now.') from None


@router.get('/market/salaries/overview')
def market_salaries_overview(country: str = Depends(market_country)):
    """Monthly salaries in the market's currency side by side: by profession and level, by skill and by city."""
    try:
        postings = _postings(country)
        return {'country': country, 'updated': postings.updated(None),
                **postings.cached_view('salaries', lambda rows: salaries_overview(rows, country))}
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market salaries overview', error)
        raise HTTPException(503, 'Salaries are unavailable right now.') from None


@router.get('/market/salaries/history')
def market_salaries_history(
    profession: str | None = Depends(market_profession),
    level: LevelFilter | None = None,
    currency: str | None = Query(None, pattern=r'^[A-Za-z]{3}$'),
    days: int = Query(30, ge=7, le=365),
    country: str = Depends(market_country),
):
    """Daily monthly-salary quantiles (p25/median/p75 with MIN_SAMPLE=5) and salary transparency share."""
    try:
        return _analytics(country).salaries_history(
            profession=profession,
            level=level,
            currency=currency.upper() if currency else None,
            days=days,
        )
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market salaries history', error)
        raise HTTPException(503, 'Salary history is unavailable right now.') from None


@router.get('/market/breakdown/history')
def market_breakdown_history(
    dimension: BreakdownDimension = Query(...),
    profession: str | None = Depends(market_profession),
    days: int = Query(30, ge=7, le=365),
    country: str = Depends(market_country),
):
    """Daily market composition across level, experience, work_format, eligibility, city, or source."""
    try:
        return _analytics(country).breakdown_history(
            dimension=dimension,
            profession=profession,
            days=days,
        )
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market breakdown history', error)
        raise HTTPException(503, 'Market breakdown history is unavailable right now.') from None


@router.get('/market/metrics/history')
def market_metrics_history(
    profession: str | None = Depends(market_profession),
    days: int = Query(30, ge=7, le=365),
    country: str = Depends(market_country),
):
    """Daily hiring velocity: open, new, closed vacancies, median days open, and unique hiring companies."""
    try:
        return _analytics(country).metrics_history(profession=profession, days=days)
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market metrics history', error)
        raise HTTPException(503, 'Market velocity history is unavailable right now.') from None


@router.get('/market/companies/weekly')
def market_companies_weekly(
    weeks: int = Query(8, ge=1, le=52),
    limit: int = Query(20, ge=1, le=50),
    country: str = Depends(market_country),
):
    """Weekly top hiring companies with open vacancy counts, salary transparency, and top professions."""
    try:
        return _analytics(country).companies_weekly(weeks=weeks, limit=limit)
    except (SQLAlchemyError, RuntimeError) as error:
        log_failure('Market companies weekly', error)
        raise HTTPException(503, 'Weekly company history is unavailable right now.') from None
