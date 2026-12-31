"""The one vacancy shape every source produces."""
from dataclasses import dataclass, field
from datetime import datetime

# How the sources spell a pay period -> how it is stored.
SALARY_PERIODS = {'year': 'annual', 'yearly': 'annual', 'annual': 'annual', 'month': 'month', 'monthly': 'month',
                  'hour': 'hour', 'hourly': 'hour'}


@dataclass(frozen=True)
class Vacancy:
    source: str
    source_id: str
    title: str
    company: str | None
    url: str  # always the posting on the source site, as the sources' terms require
    profession: str  # one of the seven CareerFlow professions
    skills: tuple[str, ...]  # canonical skill names the posting requires, see ingestion.classify
    is_remote: bool
    worldwide: bool  # remote with no restriction on where the candidate lives
    location_country: str | None = None  # ISO 3166-1 alpha-2 of the office, for on-site/hybrid jobs
    location_city: str | None = None  # normalized lowercase city slug (e.g. 'astana', 'almaty')
    work_format: str | None = None  # 'office', 'hybrid', or 'remote'
    eligible_countries: tuple[str, ...] = field(default=())  # countries the source confirmed can apply
    seniority: str | None = None
    experience: str | None = None  # required work experience when the source states it: 'none', '1-3', '3-6', '6+'
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_gross: bool | None = None
    published_at: datetime | None = None
    nice_skills: tuple[str, ...] = field(default=())  # listed only as nice to have
    skills_partial: bool = False  # skills read from a search snippet; a later run reads the full posting
    # The posting's text, kept only for sources whose pages the application tracker cannot read later (Himalayas
    # answers the server 403). Others leave it empty: everything CareerFlow needs is read from it during the run.
    description: str | None = None

    def __post_init__(self):
        # Employers write some of these links themselves; the site shows them as links to click.
        if not str(self.url).lower().startswith(('https://', 'http://')):
            raise ValueError('not a web link')
