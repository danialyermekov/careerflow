import json

from pydantic import AfterValidator, BeforeValidator, BaseModel, Field, ConfigDict, field_validator, model_validator
from typing import Optional, Literal, Annotated, Any
from datetime import datetime
from uuid import UUID

from domain.postings import eligibility_values

MAX_EXCLUDE_TERMS = 10


def parse_exclude_terms(raw: str | None) -> list[str]:
    """Split comma/semicolon-separated exclusion keywords, enforcing the 10-term limit."""
    if not raw:
        return []
    terms: list[str] = []
    seen: set[str] = set()
    for part in str(raw).replace(';', ',').split(','):
        cleaned = part.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            terms.append(cleaned)
    if len(terms) > MAX_EXCLUDE_TERMS:
        raise ValueError(f'At most {MAX_EXCLUDE_TERMS} excluded keywords are allowed.')
    return terms


# A market's code in any case.
Market = Annotated[Literal['KZ', 'RU'], BeforeValidator(lambda value: value.upper() if isinstance(value, str) else value)]


class MarketVacancyFilters(BaseModel):
    profession: Optional[str] = Field(default=None, min_length=1, max_length=100)
    place: Optional[Literal['country', 'remote']] = None
    level: Optional[Literal['junior', 'junior-1-3', 'middle', 'senior', 'lead']] = None
    city: Optional[str] = Field(default=None, max_length=60)
    work_format: Optional[Literal['office', 'hybrid', 'remote']] = None
    eligibility: Optional[Literal['kz', 'ru', 'worldwide', 'kz_listed', 'ru_listed']] = None
    fresh_days: Optional[int] = Field(default=None, ge=1, le=30)
    published_after: Optional[datetime] = None
    q: Optional[str] = Field(default=None, max_length=100)
    exclude: Optional[str] = Field(default=None, max_length=200)
    has_salary: bool = False
    min_salary: Optional[int] = Field(default=None, ge=1, le=100_000_000)
    source: Optional[Literal['hh', 'freehire', 'himalayas', 'remoteok']] = None
    skill: Optional[str] = Field(default=None, max_length=60)
    sort: Optional[Literal['newest', 'salary', 'fit']] = None
    # The market: Kazakhstan's (default) or Russia's. Saved searches keep it among their filters.
    country: Market = 'KZ'

    @model_validator(mode='after')
    def eligibility_of_the_market(self):
        if self.eligibility and self.eligibility not in eligibility_values(self.country):
            raise ValueError(f'eligibility {self.eligibility} is not one of the {self.country} market')
        return self

    @field_validator('exclude')
    @classmethod
    def validate_exclude(cls, value: str | None) -> str | None:
        if value is not None:
            parse_exclude_terms(value)
        return value

def _small(filters: dict[str, Any]) -> dict[str, Any]:
    # Kept in memory for guests and as a cache key: a megabyte of nested lists takes 27 MB there. NaN cannot be stored.
    try:
        size = len(json.dumps(filters, allow_nan=False))
    except RecursionError:
        size = None
    if size is None or size > 4000:
        raise ValueError('Too many filters.')
    return filters


Filters = Annotated[dict[str, Any], AfterValidator(_small)]


class StudentProfile(BaseModel):
    # Skills drive skill matching, the roadmap and the course search. Fields that older clients still
    # send (GPA, study field, self-ratings) are ignored.
    skills: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=200)
    lang: Literal['en', 'ru', 'kk'] = 'en'
    country: Market = 'KZ'  # the market the professions, the plan and the vacancies are taken from

class UsageEventRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    page: Optional[str] = Field(None, max_length=40)
    detail: Optional[str] = Field(None, max_length=100)

class VacancyMatchRequest(BaseModel):
    profession: str = Field(min_length=1, max_length=100)
    skills: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=200)
    country: Market = 'KZ'


class MarketVacancyMatchRequest(MarketVacancyFilters):
    skills: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=200)
    bucket: Literal['all', 'exact', 'one', 'almost', 'matched'] = 'all'
    missing_max: Optional[int] = Field(default=None, ge=0, le=3)
    # Skills of `skills` being tried out: with missing_max, only the postings that do not fit without them.
    unlocked_by: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=200)
    new_since: Optional[datetime] = None
    only_new: bool = False  # only the postings first seen after new_since
    offset: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=20, ge=1, le=50)


class SavedSearchCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=80)
    filters: MarketVacancyFilters = Field(default_factory=MarketVacancyFilters)
    notify_telegram: bool = False

    @field_validator('name')
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = ' '.join(value.split())
        if not cleaned:
            raise ValueError('Search name cannot be empty.')
        return cleaned


class SavedSearchUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    notify_telegram: Optional[bool] = None

    @field_validator('name')
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = ' '.join(value.split())
        if not cleaned:
            raise ValueError('Search name cannot be empty.')
        return cleaned

class ChatMessage(BaseModel):
    role: Literal['user', 'assistant']
    content: str = Field(max_length=16000)

class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    history: list[ChatMessage] = Field(max_length=40)
    message: str = Field(min_length=1, max_length=8000)
    deep: bool = False
    lang: Literal['en', 'ru', 'kk'] = 'en'


class TrialMessage(BaseModel):
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=1000)


class TrialRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=1000)
    history: list[TrialMessage] = Field(default_factory=list, max_length=4)
    lang: Literal['en', 'ru', 'kk'] = 'en'
    consent: Literal[True]

    @model_validator(mode='after')
    def meaningful_message(self):
        self.message = self.message.strip()
        if not self.message:
            raise ValueError('A question is required.')
        return self


RoadmapSkills = Annotated[list[Annotated[str, Field(max_length=320)]], Field(max_length=500)]  # "category::skill"
RoadmapCategory = Annotated[str, Field(max_length=100)]


class RoadmapProgressRequest(BaseModel):
    doneSkills: RoadmapSkills = Field(default_factory=list)
    categoryOrder: list[RoadmapCategory] = Field(default_factory=list, max_length=50)
    skillOrders: dict[RoadmapCategory, RoadmapSkills] = Field(default_factory=dict, max_length=50)
    selectedProfession: Optional[str] = Field(default=None, max_length=100)
    # Skills the learner (or the assistant) asked to learn first, ahead of the plan's own order.
    priority: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=50)
    # Hours a week the learner plans to study; the plan turns it into dates.
    weeklyHours: Optional[int] = Field(default=None, ge=1, le=60)
    # The next step of the plan in Telegram on Mondays, for an account with a linked chat.
    remindWeekly: bool = False


class ProgressImpactRequest(BaseModel):
    profession: str = Field(min_length=1, max_length=100)
    skills: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=200)
    done_skills: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=200)
    country: Market = 'KZ'


class LearningPathRequest(BaseModel):
    profession: str = Field(min_length=1, max_length=100)
    skills: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=200)
    lang: Literal['en', 'ru', 'kk'] = 'en'
    country: Market = 'KZ'


class CourseFilterPreferencesRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    filters: Filters = Field(default_factory=dict)


class CourseFilterRequest(BaseModel):
    skills_gaps: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=100)  # one plan's; each is a catalog search
    lang: Literal['en', 'ru', 'kk'] = 'en'
    filters: Filters

class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    type: Literal['review', 'feature', 'bug']
    title: Optional[str] = Field(default=None, max_length=120)
    rating: Optional[int] = Field(default=None, ge=1, le=5, strict=True)
    message: str = Field(default='', max_length=2000)
    reproduction_steps: str = Field(default='', max_length=2000)
    public_consent: bool = Field(default=False, strict=True)
    session_id: Optional[UUID] = None
    website: str = Field(default='', max_length=200)

    @model_validator(mode='after')
    def meaningful_feedback(self):
        self.message = self.message.strip()
        self.title = self.title.strip() if self.title else None
        self.reproduction_steps = self.reproduction_steps.strip()
        if self.type == 'review':
            if self.rating is None or self.title or self.reproduction_steps:
                raise ValueError('A review requires a rating and accepts an optional comment.')
        elif self.type == 'feature':
            if not self.title or len(self.title) < 5 or len(self.message) < 10 or self.rating is not None or self.reproduction_steps:
                raise ValueError('A feature needs a title of 5–120 characters and description of 10–2000 characters.')
        elif not self.title or not self.message or self.rating is not None:
            raise ValueError('A bug report needs a title and description.')
        return self

class FeedbackVoteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    voted: bool = Field(strict=True)


ApplicationStatus = Literal['applied', 'interview', 'offer', 'rejected', 'no_response']
RejectionReason = Literal['skills', 'experience', 'english', 'other', 'unknown']


class JobApplicationCreate(BaseModel):
    """Either a collected posting (`source`, `source_id`) or one typed in (`title`, optional `company` and `url`)."""
    model_config = ConfigDict(extra='forbid')
    source: Optional[str] = Field(default=None, min_length=1, max_length=30)
    source_id: Optional[str] = Field(default=None, min_length=1, max_length=200)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    company: Optional[str] = Field(default=None, max_length=200)
    url: Optional[str] = Field(default=None, max_length=2000, pattern=r'^https?://\S+$')
    status: ApplicationStatus = 'applied'
    note: Optional[str] = Field(default=None, max_length=2000)
    # Read from the vacancy's link (POST /applications/import) and checked by the user.
    description: Optional[str] = Field(default=None, max_length=8000)
    published_at: Optional[datetime] = None
    skills: Optional[list[Annotated[str, Field(max_length=60)]]] = Field(default=None, max_length=40)


class VacancyImport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    url: str = Field(max_length=2000, pattern=r'^https?://\S+$')


class JobApplicationUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Optional[ApplicationStatus] = None
    reason: Optional[RejectionReason] = None
    note: Optional[str] = Field(default=None, max_length=2000)
    # The note this change was written over: another one saved since then answers 409 instead of being lost.
    note_was: Optional[str] = Field(default=None, max_length=2000)
