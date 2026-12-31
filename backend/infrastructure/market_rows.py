"""Vacancies as the site keeps them in memory: thousands of rows, so without a dict for each."""
import sys
from collections.abc import Mapping
from datetime import datetime
from typing import Any

_EMPTY_TUPLE: tuple[str, ...] = ()
_ELIGIBLE_CACHE: dict[tuple[str, ...], tuple[str, ...]] = {}


def _intern_str(value: Any) -> Any:
    return sys.intern(value) if isinstance(value, str) else value


def _intern_tuple(values: Any, *, cache_tuple: bool = False) -> tuple[str, ...]:
    if not values:
        return _EMPTY_TUPLE
    result = tuple(sys.intern(item) if isinstance(item, str) else item for item in values)
    if cache_tuple:
        cached = _ELIGIBLE_CACHE.get(result)
        if cached is not None:
            return cached
        if len(_ELIGIBLE_CACHE) < 64:
            _ELIGIBLE_CACHE[result] = result
    return result


class _SlotRow(Mapping[str, Any]):
    """Read-only Mapping backed by __slots__ to avoid per-row Python dict overhead."""

    __slots__ = ()
    _FIELDS: tuple[str, ...] = ()
    _FIELD_SET: frozenset[str] = frozenset()

    def __getitem__(self, key: str) -> Any:
        if key in self._FIELD_SET:
            return getattr(self, key)
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._FIELD_SET:
            return getattr(self, key)
        return default

    def __iter__(self):
        return iter(self._FIELDS)

    def __len__(self) -> int:
        return len(self._FIELDS)

    def __contains__(self, key: object) -> bool:
        return key in self._FIELD_SET


class VacancyRow(_SlotRow):
    _FIELDS = (
        'source', 'source_id', 'title', 'company', 'url', 'profession',
        'skills', 'nice_skills', 'location_country', 'location_city',
        'work_format', 'is_remote', 'worldwide', 'eligible_countries',
        'seniority', 'experience', 'salary_min', 'salary_max',
        'salary_currency', 'salary_period', 'salary_gross', 'published_at', 'first_seen_at', 'last_seen_at',
    )
    _FIELD_SET = frozenset((*_FIELDS, 'elsewhere', 'first_listed_at'))
    __slots__ = (*_FIELDS, 'elsewhere', 'first_listed_at')

    def __init__(self, mapping: Mapping[str, Any]) -> None:
        self.elsewhere: tuple[VacancyRow, ...] = ()  # the same job in other cities (domain.postings.distinct_postings)
        self.first_listed_at: datetime | None = None  # by an older copy of the job, from there too
        self.source = _intern_str(mapping['source'])
        self.source_id = mapping['source_id']
        self.title = mapping['title']
        self.company = _intern_str(mapping['company'])
        self.url = mapping['url']
        self.profession = _intern_str(mapping['profession'])
        self.skills = _intern_tuple(mapping['skills'])
        self.nice_skills = _intern_tuple(mapping['nice_skills'])
        self.location_country = _intern_str(mapping['location_country'])
        self.location_city = _intern_str(mapping.get('location_city'))
        self.work_format = _intern_str(mapping.get('work_format'))
        self.is_remote = mapping['is_remote']
        self.worldwide = mapping['worldwide']
        self.eligible_countries = _intern_tuple(mapping['eligible_countries'], cache_tuple=True)
        self.seniority = _intern_str(mapping['seniority'])
        self.experience = _intern_str(mapping['experience'])
        self.salary_min = mapping['salary_min']
        self.salary_max = mapping['salary_max']
        self.salary_currency = _intern_str(mapping['salary_currency'])
        self.salary_period = _intern_str(mapping['salary_period'])
        self.salary_gross = mapping.get('salary_gross')
        self.published_at = mapping['published_at']
        self.first_seen_at = mapping['first_seen_at']
        self.last_seen_at = mapping['last_seen_at']


class MarketPostingRow(_SlotRow):
    _FIELDS = (
        'source', 'profession', 'skills', 'company', 'title',
        'seniority', 'experience', 'location_country',
        'published_at', 'first_seen_at', 'last_seen_at',
    )
    _FIELD_SET = frozenset((*_FIELDS, 'elsewhere', 'first_listed_at'))
    __slots__ = (*_FIELDS, 'elsewhere', 'first_listed_at')

    def __init__(self, mapping: Mapping[str, Any]) -> None:
        self.elsewhere: tuple[MarketPostingRow, ...] = ()  # both are set by domain.postings.distinct_postings, as in VacancyRow
        self.first_listed_at: datetime | None = None
        self.source = _intern_str(mapping['source'])
        self.profession = _intern_str(mapping['profession'])
        self.skills = _intern_tuple(mapping['skills'])
        self.company = _intern_str(mapping['company'])
        self.title = mapping['title']
        self.seniority = _intern_str(mapping['seniority'])
        self.experience = _intern_str(mapping['experience'])
        self.location_country = _intern_str(mapping['location_country'])
        self.published_at = mapping['published_at']
        self.first_seen_at = mapping['first_seen_at']
        self.last_seen_at = mapping['last_seen_at']
