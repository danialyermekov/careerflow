"""Explicit public JSON contracts; optional fields are excluded when absent."""
from typing import Literal
from datetime import date, datetime

from pydantic import BaseModel, Field, JsonValue, field_validator

from api.schemas.requests import StudentProfile


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    detail: str | ErrorDetail


class StatusResponse(BaseModel):
    status: str


class DeletedResponse(BaseModel):
    deleted: bool


class SubmittedResponse(BaseModel):
    submitted: bool


class ChatResponse(BaseModel):
    response: str


class TranscriptionResponse(BaseModel):
    text: str


class ResumeResponse(BaseModel):
    filename: str
    skills: list[str]
    unknown: list[str]  # listed among the skills, but not known to the site: they do not count in the matching
    role: str
    text_preview: str


class CourseResponse(BaseModel):
    title: str | None
    platform: str | None
    rating: float
    reviews: int
    course_url: str | None
    description: str | None = None
    difficulty: str | None = None
    level: str | None = None
    certificate: bool | None = None
    language: str | None = None
    price_type: str | None = None
    price: float | None = None
    access: str | None = None  # 'audit': free to study, certificate paid (Coursera)
    checked_at: str | None = None  # date the free-course refresh last found the link alive
    hours: int | float | None = None  # how long the course takes, when its source says


class SkillCourses(BaseModel):
    courses: list[CourseResponse]


RoadmapCourses = dict[str, dict[str, SkillCourses]]
SkillGroups = dict[str, list[str]]


class RoadmapSummary(BaseModel):
    full: SkillGroups
    gap: SkillGroups
    roadmap_with_courses: RoadmapCourses
    instead: dict[str, str] = Field(default_factory=dict)  # a skill the plan leaves out -> the one that does its job


class DemandScore(BaseModel):
    market_share: float
    trend_score: float | None = None  # built-in 2023 profiles only
    predicted_vacancies: int | None = None  # built-in 2023 profiles only: forecast for the week
    market_signal: float | None = None  # live profiles: smoothed share used in ranking
    vacancies: int | None = None  # live profiles: vacancies collected in the last 30 days


class ScoringWeights(BaseModel):
    skill_matcher: float
    demand_trend: float | None = None  # absent when ranking from live vacancies
    demand_market_share: float


class RecommendationResponse(BaseModel):
    top_profession: str
    session_id: str
    alternative_profession: str
    final_scores: dict[str, float]
    skill_scores: dict[str, float]
    demand_scores: dict[str, DemandScore]
    scoring_weights: ScoringWeights
    roadmap_with_courses: RoadmapCourses
    full_roadmap: SkillGroups
    roadmaps_by_profession: dict[str, RoadmapSummary]
    context: str
    # Skills of the profile nothing can match; results saved before this field have none.
    unrecognized_skills: list[str] = Field(default_factory=list)
    skill_suggestions: dict[str, str] = Field(default_factory=dict)
    form_data: StudentProfile = Field(alias='_formData')
    persistent: bool = False


class VacancyMatch(BaseModel):
    title: str
    company: str | None = None
    url: str
    source: str
    source_id: str | None = None  # with source, identifies the posting for the application tracker
    seniority: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_gross: bool | None = None
    worldwide: bool
    is_remote: bool = True
    location_country: str | None = None
    location_city: str | None = None
    other_cities: list[str] = []  # of a job open in several
    work_format: str | None = None
    eligibility: Literal['kz', 'ru', 'worldwide', 'kz_listed', 'ru_listed'] | None = None  # why a resident of the market's country can apply
    published_at: datetime | None = None
    matched_skills: list[str]
    missing_skills: list[str]
    nice_skills: list[str] = []


class MarketSkill(BaseModel):
    skill: str
    share: float
    known: bool
    vacancies: int = 0  # vacancies that require the skill
    unlocks: int = 0  # for a missing skill: vacancies where it is the only missing one


class MarketProfile(BaseModel):
    sample: int
    reliable: bool
    coverage: float | None = None
    skills: list[MarketSkill]


class VacancyMatchesResponse(BaseModel):
    profession: str
    total: int
    days: int
    ready: list[VacancyMatch]
    almost: list[VacancyMatch]
    market: MarketProfile
    # Counts of the same vacancies: seniority (junior, middle, senior, lead, unknown), place (country, remote), sources.
    breakdown: dict[str, dict[str, int]] = {}


class WeeklyLearn(BaseModel):
    skill: str
    unlocks: int  # new vacancies this week where it is the only missing skill


class WeeklySummaryResponse(BaseModel):
    profile: bool  # false: the user has no saved result yet, and nothing else is returned
    profession: str | None = None
    country: str | None = None
    days: int | None = None
    since: date | None = None
    new: int = 0  # the profession's open vacancies first seen this week
    ready: int = 0
    almost: int = 0
    in_country: int = 0
    remote: int = 0
    vacancies: list[VacancyMatch] = []
    learn: WeeklyLearn | None = None


class MarketDay(BaseModel):
    day: date
    open: int
    new: int
    reconstructed: bool  # filled in from stored vacancies, not counted on the day


class MarketProfession(BaseModel):
    profession: str
    open: int
    change: int  # open on the last day minus open on the first day of the window
    series: list[int]  # open vacancies on each day of `series`


class MarketSkillTrend(BaseModel):
    skill: str
    open: int
    share: float  # of open vacancies on the last day
    change: float  # share change since the first day, as a fraction (0.031 = 3.1 percentage points)


class MarketSnapshot(BaseModel):
    open: int
    country: int  # located in the country
    remote: int  # remote vacancies open to its residents
    sources: dict[str, int]


class MarketPlaces(BaseModel):
    day: date
    kazakhstan: int
    russia: int
    remote: int  # open to residents of Kazakhstan or Russia
    reconstructed: bool


class MarketNote(BaseModel):
    day: date
    kind: Literal['source', 'rules']  # a source was first collected, or the counting rules changed
    source: str | None = None


class MarketResponse(BaseModel):
    country: str
    profession: str | None = None
    place: str | None = None  # 'country' or 'remote' when filtered by place
    level: str | None = None  # 'junior' when only postings open to juniors are counted
    days: int
    updated: date | None = None
    counted_since: date | None = None  # first day counted on the day itself; earlier days are reconstructed
    compared_from: date | None = None  # changes compare the last day with this one (see application.market_history)
    skills_compared_from: date | None = None  # the same for skills: the last day itself when their change cannot be measured
    series: list[MarketDay]
    professions: list[MarketProfession]
    skills: list[MarketSkillTrend]
    snapshot: MarketSnapshot
    notes: list[MarketNote] = []
    everywhere: list[MarketPlaces] = []  # both markets, each posting once; only in Kazakhstan's unfiltered answer


class CoursesResponse(BaseModel):
    courses_by_skills: dict[str, list[CourseResponse]]


class RecommendationStateResponse(BaseModel):
    results: RecommendationResponse
    # Empty progress and historical arbitrary preferences must survive unchanged.
    progress: dict[str, JsonValue]
    filters: dict[str, JsonValue]


class HistoryResult(BaseModel):
    """The part of a result a list shows; GET /recommendation/{id}/state has the whole of it."""
    session_id: str
    top_profession: str
    final_scores: dict[str, float]
    form_data: StudentProfile = Field(alias='_formData')


class HistoryItem(BaseModel):
    id: str
    createdAt: str
    updatedAt: str
    top_profession: str
    selectedProfession: str
    skillsCount: int | None = None
    results: HistoryResult
    progress: dict[str, JsonValue]


class HistoryResponse(BaseModel):
    items: list[HistoryItem]


class ProgressResponse(BaseModel):
    saved: bool
    persistent: bool | None = None
    progress: dict[str, JsonValue]


class ProgressImpactResponse(BaseModel):
    profession: str
    marked_count: int
    key_skills_before: int
    key_skills_after: int
    key_skills_total: int
    demand_coverage_before: float | None = None
    demand_coverage_after: float | None = None
    ready_vacancies_before: int | None = None
    ready_vacancies_after: int | None = None
    rank_before: int | None = None
    rank_after: int | None = None
    total_professions: int = 0
    score_before: float | None = None
    score_after: float | None = None


class LearningPathStep(BaseModel):
    category: str
    skill: str
    hours: int
    hours_estimated: bool
    share: float
    unlocks: int
    gain: int
    ready_after: int


class LearningPathResponse(BaseModel):
    profession: str
    total: int
    ready_before: int
    steps: list[LearningPathStep]


class FiltersResponse(BaseModel):
    saved: bool
    persistent: bool | None = None
    filters: dict[str, JsonValue]


class AccountResponse(BaseModel):
    id: str
    display_name: str
    deletion_pending: bool


class PublicFeedbackItem(BaseModel):
    id: str
    type: Literal['review', 'feature']
    title: str | None
    message: str
    rating: int | None
    created_at: str
    development_status: str | None
    roadmap_key: str | None
    developer_feedback: bool
    votes: int
    voted: bool
    display_name: str

    @field_validator('created_at', mode='before')
    @classmethod
    def iso_date(cls, value: datetime | str) -> str:
        return value.isoformat() if isinstance(value, datetime) else value


class PublicFeedbackResponse(BaseModel):
    items: list[PublicFeedbackItem]
    has_more: bool


class VoteResponse(BaseModel):
    votes: int
    voted: bool


class PreviewStatusResponse(BaseModel):
    available: bool
    remaining: int
    total: int
    provider: Literal['gemini']
    model: str | None = None


class AssistantAction(BaseModel):
    """An action the assistant proposed; the page runs it only after the user confirms."""
    action: Literal['open_profession', 'open_roadmap', 'compare_professions', 'mark_skills_done', 'prioritize_skills',
                    'set_course_filters', 'add_skills', 'track_application', 'update_application']
    profession: str | None = None
    skills: list[str] | None = None
    filters: dict[str, str] | None = None  # set_course_filters
    source: str | None = None  # track_application
    source_id: str | None = None
    application_id: str | None = None  # update_application
    status: str | None = None
    reason: str | None = None
    title: str | None = None  # the vacancy or application named on the button
    company: str | None = None


class PreviewChatResponse(ChatResponse):
    remaining: int
    provider: Literal['gemini']
    actions: list[AssistantAction] = []
