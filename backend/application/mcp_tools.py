"""The MCP tools: one function each, named as the tool, over the market services already in memory."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import get_close_matches
from functools import cached_property
from typing import Any
from urllib.parse import urlparse

from application.course_lookup import OTHER_LANGUAGES, free_courses
from application.employers import employer_key, employers_open
from application.market_analytics import MarketAnalytics
from application.market_history import enough_history, MarketHistory, segment, SKILL_MIN_SHARE
from application.market_vacancies import MarketVacancies
from application.mcp_arguments import (
    city_note,
    compact_vacancy,
    comparable_window,
    format_salary,
    history_days,
    iso,
    join_notes,
    listed_but_unknown,
    normalize_level,
    parse_bool,
    parse_min_salary,
    parse_since,
    parse_skills_arg,
    resolve_choice,
    resolve_city,
    resolve_country,
    resolve_place,
    resolve_professions,
    skill_shares,
    search_note,
    translate_sources,
    unrecognized,
)
from application.mcp_catalog import MCP_TOOLS, VACANCY_SOURCES
from application.profession_names import LANGUAGE_ALIASES, PROFESSION_ALIASES, PROFESSIONS, resolve_profession
from application.profession_pages import MIN_SAMPLE, newly_posted, professions_overview, salaries_by_level, salary_summary
from application.skill_pages import resolve_skill, skill_overview
from application.source_names import source_display
from application.vacancy_import import HH_URL
from application.vacancy_matches import canonical_skills, known_skills
from domain.languages import LANGUAGE_MIN_JOBS, LANGUAGES
from domain.postings import (
    effective_work_format,
    eligibility,
    eligibility_values,
    every_city,
    is_junior,
    MARKETS as MARKET_CODES,
    normalize_city,
    VACANCY_LEVELS,
    WORK_FORMATS,
)
from ingestion.analytics import BREAKDOWN_DIMENSIONS
from ingestion.classify import extract_skills as classify_extract_skills

RISING_MIN_PP = 0.01
MAX_EXTRACT_TEXT_LEN = 20_000


def most_named(counts: Counter, limit: int) -> list[str]:
    """The most frequent names; equal ones by name, so that the answer does not change between restarts."""
    return [name for name, _ in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]]


@dataclass
class ToolCall:
    """One call: its arguments and the services. A service is built when a tool first asks for it."""
    args: dict[str, Any]
    get_history: Callable[[str], MarketHistory]
    get_postings: Callable[[str], MarketVacancies]
    get_analytics: Callable[[str], MarketAnalytics] | None
    now: Callable[[], datetime]
    adjusted: dict[str, dict[str, int]] = field(default_factory=dict)  # numbers out of their range: asked for and used

    def number(self, name: str, default: int, low: int, high: int) -> int:
        raw = self.args.get(name)
        if raw is None or raw == '':
            return default
        asked = int(raw)
        used = max(low, min(high, asked))
        if used != asked:
            self.adjusted[name] = {'asked': asked, 'used': used}
        return used

    @cached_property
    def country(self) -> str:
        return resolve_country(self.args.get('country'))

    @cached_property
    def history(self) -> MarketHistory:
        return self.get_history(self.country)

    @cached_property
    def postings(self) -> MarketVacancies:
        return self.get_postings(self.country)

    @cached_property
    def analytics(self) -> MarketAnalytics:
        if self.get_analytics is None:
            raise RuntimeError('Analytics service is not configured.')
        return self.get_analytics(self.country)


TOOLS: dict[str, Callable[[ToolCall], dict[str, Any]]] = {}


def tool(run: Callable[[ToolCall], dict[str, Any]]) -> Callable[[ToolCall], dict[str, Any]]:
    TOOLS[run.__name__] = run
    return run


@tool
def extract_skills(call: ToolCall) -> dict[str, Any]:
    args = call.args
    raw_text = args.get('text')
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError('`text` must be a non-empty string (CV, bio, or skills text).')
    snippet = raw_text[:MAX_EXTRACT_TEXT_LEN]
    found = list(classify_extract_skills(snippet))
    # Also catch bare comma-separated short tokens via canonical_skills
    if ',' in snippet or ';' in snippet:
        extra = sorted(canonical_skills(parse_skills_arg(snippet)))
        for sk in extra:
            if sk not in found:
                found.append(sk)
    return {
        'skills': found,
        'count': len(found),
        'truncated': len(raw_text) > MAX_EXTRACT_TEXT_LEN,
        **listed_but_unknown(snippet),
        'note': 'Canonical CareerFlow skill names; pass directly into match_skills_to_vacancies or what_if_skills.',
    }


def _open_rows(call: ToolCall, prof: str | None, place: str | None, level: str | None) -> list[dict]:
    """The open postings an answer counts. Every number of one answer comes from this list: the history is read and kept
    apart from it, and for a while after a collection the two were of different days."""
    rows = call.postings.open_postings(prof)
    return segment(rows, call.country, prof, place, level) if place or level else rows


def _open_counts(rows: list[dict], country: str) -> dict[str, Any]:
    in_country = sum(row.get('location_country') == country for row in rows)
    return {'open': len(rows), 'in_country': in_country, 'remote': len(rows) - in_country}


def _open_sources(rows: list[dict], country: str) -> dict[str, int]:
    return dict(Counter(source_display(row.get('source'), row.get('url'), country) for row in rows).most_common())


def _open_skills(rows: list[dict]) -> list[dict]:
    """Skills by the share of the postings that ask for them, those above the market page's threshold."""
    counts = Counter(skill for row in rows for skill in set(row.get('skills') or ()))
    ranked = [{'skill': skill, 'open': count, 'share': count / len(rows)}
              for skill, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]
    return [row for row in ranked if row['share'] >= SKILL_MIN_SHARE]


def _junior_counts(rows: list[dict]) -> dict[str, Any]:
    juniors = sum(map(is_junior, rows))
    return {'junior_open': juniors, 'junior_share_pct': round(juniors / len(rows) * 100, 1) if len(rows) >= MIN_SAMPLE else None}


def _targets(names: list[str]) -> list[Any]:
    """What to ask the postings for, one by one. Languages overlap each other and their professions, so with one among
    several names they are asked for together and a posting is found once."""
    if len(names) > 1 and any(name in LANGUAGES for name in names):
        return [tuple(names)]
    return list(names) or [None]


@tool
def list_roles(call: ToolCall) -> dict[str, Any]:
    country, postings = call.country, call.postings
    open_by_prof = Counter(str(row['profession']) for row in postings.open_postings(None))
    aliases_by_prof: dict[str, list[str]] = {p: [] for p in PROFESSIONS}
    for alias, canon in PROFESSION_ALIASES.items():
        if canon in aliases_by_prof and alias.isascii():
            aliases_by_prof[canon].append(alias)
    return {
        'country': country,
        'updated': postings.updated(None),
        'roles': [
            {
                'profession': prof,
                'aliases': aliases_by_prof[prof],
                'open': open_by_prof[prof],
            }
            for prof in PROFESSIONS
        ],
        'languages': [
            {
                'profession': item['profession'],
                'aliases': [alias for alias, name in LANGUAGE_ALIASES.items() if name == item['profession']],
                'open': item['open'],
            }
            for item in postings.cached_view('all_languages', lambda rows: professions_overview(rows, names=LANGUAGES, country=country))
        ],
        'languages_note': 'Developers by language, counted inside Backend Developer, Software Engineer and Embedded Engineer; a posting '
                          'naming two languages is in both, so do not add these to the roles. The site lists a language from '
                          f'{LANGUAGE_MIN_JOBS} open vacancies: with fewer its shares and salaries are noise.',
    }


def _by_link(rows: list[dict], link: str) -> dict | None:
    """The posting behind a link copied from a browser, which differs from the stored one in the query, `www` or the hh site."""
    if not link.lower().startswith(('http://', 'https://')):
        return None
    if hh := HH_URL.match(link):
        return next((row for row in rows if row.get('source') == 'hh' and str(row.get('source_id')) == hh.group(1)), None)

    def page(url: str) -> tuple[str, str]:
        parts = urlparse(url)
        return (parts.hostname or '').lower().removeprefix('www.'), parts.path.rstrip('/')

    same = {(row.get('source'), row.get('source_id')): row for row in rows if page(str(row.get('url') or '')) == page(link)}
    return next(iter(same.values())) if len(same) == 1 else None  # several: the query tells them apart, and it did not match


def _find_vacancy(rows: list[dict], raw_id: str) -> dict | None:
    if ':' in raw_id and not raw_id.startswith(('http://', 'https://')):
        src, sid = raw_id.split(':', 1)
        src_low = src.strip().lower()
        sid_clean = sid.strip()
        for r in rows:
            if (r.get('source') or '').lower() == src_low and str(r.get('source_id') or '') == sid_clean:
                return r
    for r in rows:
        if str(r.get('url') or '').strip() == raw_id or str(r.get('source_id') or '') == raw_id:
            return r
    return _by_link(rows, raw_id)


@tool
def get_vacancy(call: ToolCall) -> dict[str, Any]:
    args = call.args
    raw_id = str(args.get('id') or '').strip()
    if not raw_id:
        raise ValueError('`id` is required (pass id from search_vacancies, e.g. "hh:12345", or vacancy url).')
    explicit_country = args.get('country')
    if explicit_country is not None and str(explicit_country).strip():
        candidates = (resolve_country(explicit_country),)
    else:
        candidates = MARKET_CODES
    country = candidates[0]
    matched_row: dict | None = None
    for candidate in candidates:
        rows = [posting for row in call.get_postings(candidate).open_postings(None) for posting in (row, *(row.get('elsewhere') or ()))]
        found = _find_vacancy(rows, raw_id)
        if found is not None:
            matched_row = found
            country = candidate
            break
    if matched_row is None:
        if len(candidates) == 1:
            raise ValueError(f'Open vacancy "{raw_id}" not found in {country} market.')
        raise ValueError(f'Open vacancy "{raw_id}" not found in any market ({", ".join(MARKET_CODES)}).')
    req_skills = list(dict.fromkeys(matched_row.get('skills') or ()))
    nice_skills = [s for s in dict.fromkeys(matched_row.get('nice_skills') or ()) if s not in req_skills]
    pub = matched_row.get('published_at') or matched_row.get('first_seen_at')
    out: dict[str, Any] = {
        'id': f"{matched_row['source']}:{matched_row['source_id']}",
        'country': country,
        'title': matched_row.get('title') or '',
        'profession': matched_row.get('profession') or '',
        'source': source_display(matched_row.get('source'), matched_row.get('url'), country),
        'url': matched_row.get('url') or '',
        'required_skills': req_skills,
        'nice_skills': nice_skills,
        'description_policy': 'Full posting text is omitted by MCP (hh.kz/hh.ru terms); open url for full text.',
    }
    company_name = (matched_row.get('company') or '').strip()
    if company_name:
        out['company'] = company_name
    lvl = normalize_level(matched_row)
    if lvl:
        out['level'] = lvl
    if matched_row.get('experience'):
        out['experience'] = matched_row['experience']
    if matched_row.get('location_city'):
        out['city'] = matched_row['location_city']
    wf = effective_work_format(matched_row)
    if wf:
        out['work_format'] = wf
    elig_val = eligibility(matched_row, country)
    if elig_val:
        out['eligibility'] = elig_val
    sal = format_salary(matched_row)
    if sal:
        out['salary'] = sal
    if pub:
        out['published'] = pub.isoformat()[:10] if isinstance(pub, datetime) else str(pub)[:10]
    return out


@tool
def top_companies(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    prof = resolve_profession(args.get('profession'))
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    work_format = resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
    elig = resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
    source = resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')
    city = resolve_city(args.get('city'), country)
    limit = call.number('limit', 20, 1, 50)
    items = postings.companies(
        profession=prof, place=place, level=level, city=city,
        work_format=work_format, source=source, eligibility_filter=elig, limit=limit,
    )
    return {
        'country': country,
        'profession': prof,
        'city': city,
        'work_format': work_format,
        'level': level,
        'updated': postings.updated(prof),
        'companies': [
            {
                'company': row['company'],
                'open': int(row['open']),
                'with_salary': int(row['with_salary']),
                'top_skills': list(row['top_skills']),
                'sources': list(row['sites']),
            }
            for row in items
        ],
        **city_note({city: country} if city else {}, len(items)),
    }


@tool
def market_overview(call: ToolCall) -> dict[str, Any]:
    args, country, history = call.args, call.country, call.history
    prof = resolve_profession(args.get('profession'))
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    data = history.get(prof, 30, place, level)
    rows, updated = _open_rows(call, prof, place, level), call.postings.updated(prof)
    # The history gives only the change, and only when its last day is the one counted here.
    changes = {p['profession']: int(p.get('change') or 0) for p in data.get('professions') or []} if iso(data.get('updated')) == updated else {}
    professions = Counter({prof: len(rows)} if prof in LANGUAGES else (str(row['profession']) for row in rows))
    return {
        'country': country,
        'profession': prof,
        'place': place,
        'level': level,
        'updated': updated,
        **_open_counts(rows, country),
        'new_7d': newly_posted(rows, call.now()),
        'sources': _open_sources(rows, country),
        'top_professions': [{'profession': name, 'open': professions[name], 'change': changes.get(name)} for name in most_named(professions, 10)],
        'top_skills': skill_shares(_open_skills(rows)[:10]),
    }


@tool
def search_vacancies(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    profs = resolve_professions(args.get('profession'))
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    work_format = resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
    elig = resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
    source = resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')
    city = resolve_city(args.get('city'), country)
    pub_after = parse_since(args.get('since'), call.now())
    min_sal = parse_min_salary(args.get('min_salary'), country)
    has_sal = parse_bool(args.get('salary_only'), 'salary_only') or (min_sal is not None)
    limit = call.number('limit', 20, 1, 50)
    q = str(args['query']).strip()[:100] if args.get('query') else None
    company = str(args['company']).strip()[:100] if args.get('company') else None
    exclude = str(args['exclude']).strip()[:200] if args.get('exclude') else None

    targets = _targets(profs)
    all_items: list[dict] = []
    total = 0
    agg_sites: Counter[str] = Counter()
    agg_with_sal = 0
    updated: str | None = None
    for target_prof in targets:
        res = postings.get(
            target_prof, place, level, 0, limit,
            q=q, has_salary=has_sal, source=source, city=city,
            work_format=work_format, published_after=pub_after,
            eligibility_filter=elig, exclude=exclude, min_salary=min_sal,
            company=company,
        )
        total += int(res.get('total') or 0)
        updated = updated or res.get('updated')
        agg_with_sal += int(res.get('with_salary') or 0)
        agg_sites.update(res.get('sites') or {})
        all_items.extend(res.get('items') or [])
    all_items.sort(key=lambda r: str(r.get('published_at') or ''), reverse=True)
    page = [compact_vacancy(it, country) for it in all_items[:limit]]
    page_sources = Counter(it['source'] for it in page)
    return {
        'country': country,
        'updated': updated,
        'total': total,
        'shown': len(page),
        'aggregates': {
            'sources': dict(agg_sites.most_common()),
            'with_salary': agg_with_sal,
        },
        'page_aggregates': {
            'sources': dict(page_sources),
            'with_salary': sum(1 for it in page if 'salary' in it),
        },
        **join_notes(city_note({city: country} if city else {}, total),
                     {} if total else search_note(postings.open_postings(None), country, company, q)),
        'items': page,
    }


@tool
def top_skills(call: ToolCall) -> dict[str, Any]:
    args, country = call.args, call.country
    prof = resolve_profession(args.get('profession'))
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    limit = call.number('limit', 15, 1, 30)
    rows = _open_rows(call, prof, place, level)
    return {
        'country': country,
        'profession': prof,
        'place': place,
        'level': level,
        'updated': call.postings.updated(prof),
        'open': len(rows),
        'skills': skill_shares(_open_skills(rows)[:limit]),
    }


def _level_salaries(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in ('level', 'open', 'with_salary', 'groups')}


@tool
def salary_stats(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    prof = resolve_profession(args.get('profession'))
    if not prof:
        raise ValueError('`profession` is required.')
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    rows = _open_rows(call, prof, place, level)
    summary = salary_summary(rows)
    return {
        'country': country,
        'profession': prof,
        'place': place,
        'level': level,
        'updated': postings.updated(prof),
        'min_sample_per_currency': MIN_SAMPLE,
        **summary,
        'levels': [] if level else [_level_salaries(row) for row in salaries_by_level(rows)],
    }


@tool
def compare_professions(call: ToolCall) -> dict[str, Any]:
    args, country = call.args, call.country
    profs = resolve_professions(args.get('professions'))
    if len(profs) < 2 or len(profs) > 6:
        raise ValueError('Pass between 2 and 6 professions to compare.')
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    updated: str | None = None
    compared = []
    for prof in profs:
        rows = _open_rows(call, prof, place, level)
        updated = updated or call.postings.updated(prof)
        sal = salary_summary(rows)
        compared.append({
            'profession': prof,
            **_open_counts(rows, country),
            'new_7d': newly_posted(rows, call.now()),
            **({'junior_open': None, 'junior_share_pct': None} if place or level else _junior_counts(rows)),
            'with_salary': int(sal['with_salary']),
            'salaries': sal['groups'],
            'sources': _open_sources(rows, country),
            'top_skills': [s['skill'] for s in _open_skills(rows)[:5]],
        })
    return {
        'country': country,
        'place': place,
        'level': level,
        'updated': updated,
        'min_sample_per_currency': MIN_SAMPLE,
        'professions': compared,
    }


@tool
def match_skills_to_vacancies(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    skills = parse_skills_arg(args.get('skills'))
    if not skills:
        raise ValueError('`skills` must contain at least one skill (e.g. ["python", "sql"]).')
    profs = resolve_professions(args.get('profession'))
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    work_format = resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
    elig = resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
    city = resolve_city(args.get('city'), country)
    pub_after = parse_since(args.get('since'), call.now())
    min_sal = parse_min_salary(args.get('min_salary'), country)
    has_sal = min_sal is not None
    company = str(args['company']).strip()[:100] if args.get('company') else None
    exclude = str(args['exclude']).strip()[:200] if args.get('exclude') else None
    missing_max = None if 'missing_max' in args and args['missing_max'] is None else call.number('missing_max', 1, 0, 3)
    limit = call.number('limit', 20, 1, 25)

    targets = _targets(profs)
    counts = {'all': 0, 'missing_0': 0, 'missing_1': 0, 'missing_2_3': 0}
    matched_total = 0
    agg_sites: Counter[str] = Counter()
    agg_with_sal = 0
    top_missing_acc: dict[str, list[int]] = {}
    raw_items: list[dict] = []
    updated = None

    for target_prof in targets:
        res = postings.match(
            skills, target_prof, place, level, 0, limit,
            has_salary=has_sal, city=city, work_format=work_format,
            published_after=pub_after, eligibility_filter=elig,
            exclude=exclude, min_salary=min_sal, sort='fit',
            missing_max=missing_max, company=company,
        )
        c = res.get('counts') or {}
        counts['all'] += int(c.get('all') or 0)
        counts['missing_0'] += int(c.get('exact') or 0)
        counts['missing_1'] += int(c.get('one') or 0)
        counts['missing_2_3'] += int(c.get('almost') or 0)
        matched_total += int(res.get('total') or 0)
        agg_with_sal += int(res.get('with_salary') or 0)
        agg_sites.update(res.get('sites') or {})
        updated = updated or res.get('updated')
        for tm in res.get('top_missing') or []:
            sk = str(tm['skill'])
            entry = top_missing_acc.setdefault(sk, [0, 0])
            entry[0] += int(tm.get('count') or 0)
            entry[1] += int(tm.get('only_missing') or 0)
        raw_items.extend(res.get('items') or [])

    raw_items.sort(key=lambda it: (len(it.get('missing_skills') or []), -len(it.get('matched_skills') or [])))
    page = [compact_vacancy(it, country) for it in raw_items[:limit]]
    top_missing = [
        {'skill': sk, 'count': vals[0], 'only_missing': vals[1]}
        for sk, vals in sorted(top_missing_acc.items(), key=lambda kv: (-kv[1][0], kv[0]))[:10]
    ]
    return {
        'country': country,
        'updated': updated,
        'total_open': counts['all'],
        'counts': counts,
        'ready_count': counts['missing_0'] + (0 if missing_max == 0 else counts['missing_1']),
        'matched_count': matched_total,
        'missing_max': missing_max,
        'shown': len(page),
        'aggregates': {
            'sources': dict(agg_sites.most_common()),
            'with_salary': agg_with_sal,
            'top_missing_skills': top_missing,
        },
        'page_aggregates': {
            'sources': dict(Counter(it['source'] for it in page)),
            'with_salary': sum(1 for it in page if 'salary' in it),
        },
        **unrecognized(skills),
        **join_notes(city_note({city: country} if city else {}, counts['all']),
                     {} if counts['all'] else search_note(postings.open_postings(None), country, company)),
        'items': page,
    }


@tool
def role_brief(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    prof = resolve_profession(args.get('profession'))
    if not prof:
        raise ValueError('`profession` is required.')
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    rows = _open_rows(call, prof, place, level)
    sal = salary_summary(rows)
    vac = postings.get(prof, place, level, 0, 1)
    out: dict[str, Any] = {
        'country': country,
        'profession': prof,
        'place': place,
        'level': level,
        'updated': postings.updated(prof),
        **_open_counts(rows, country),
        'new_7d': newly_posted(rows, call.now()),
        'min_sample_per_currency': MIN_SAMPLE,
        'with_salary': int(sal['with_salary']),
        'salaries': sal['groups'],
        'sources': _open_sources(rows, country),
        'top_skills': skill_shares(_open_skills(rows)[:10]),
        'top_cities': list(vac.get('cities') or [])[:10],
        'top_cities_note': 'Employer city; may include remote jobs based abroad that accept this country.',
    }
    if not place and not level:
        out |= _junior_counts(rows)
    return out


@tool
def skill_brief(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    raw = str(args.get('skill') or '').strip()
    if not raw:
        raise ValueError('`skill` is required.')
    skill = resolve_skill(raw)
    if not skill:
        raise ValueError(f'Unknown skill: "{raw[:60]}". Pass one skill name, e.g. "python", "k8s" or "power bi".')
    lang = str(args.get('lang') or 'en').strip().lower()
    if lang not in OTHER_LANGUAGES:
        raise ValueError('`lang` must be en, ru or kk.')
    # The key of GET /market/skill: the site's page and this tool share one kept answer.
    found = postings.cached_view(('skill', skill), lambda rows: skill_overview(rows, skill, country))
    return {
        'country': country,
        'skill': skill,
        'updated': postings.updated(None),
        'open': found['open'],
        'share_pct': _percent(found['share']),
        'in_country': found['in_country'],
        'remote': found['remote'],
        'new_7d': found['new_7d'],
        'junior_open': found['junior'],
        'min_sample_per_currency': MIN_SAMPLE,
        'with_salary': found['with_salary'],
        'salaries': found['groups'],
        'market_salary': found['market_salary'],
        'levels': [_level_salaries(row) for row in found['levels']],
        'professions': [{'profession': row['profession'], 'open': row['open'], 'share_pct': _percent(row['share'])}
                        for row in found['professions']],
        'asked_with': skill_shares(found['with']),
        'free_courses': free_courses(skill, lang),
        'shares_note': 'share_pct: of all open vacancies; in professions, of that profession\'s own; in asked_with, of the '
                       'vacancies that ask for this skill.',
    }


def _percent(share: float | None) -> float | None:
    return None if share is None else round(share * 100, 1)


def _of_level_and_source(rows: list[dict], country: str, level: str | None, source: str | None) -> list[dict]:
    if level:
        rows = segment(rows, country, None, None, level)
    return [row for row in rows if not source or (row.get('source') or '').lower() == source]


@tool
def get_cities_breakdown(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    prof = resolve_profession(args.get('profession'))
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    source = resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')
    top = call.number('top', 15, 1, 30)
    rows = postings.open_postings(prof)
    total_open = len(_of_level_and_source(rows, country, level, source))
    by_loc: dict[str, list[dict]] = {}
    for r in _of_level_and_source([posting for row in rows for posting in every_city(row)], country, level, source):
        slug = r.get('location_city') or ('remote' if r.get('is_remote') else 'unspecified')
        by_loc.setdefault(str(slug), []).append(r)
    locations = []
    for slug, loc_rows in sorted(by_loc.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]:
        fmts = Counter(effective_work_format(r) or 'unspecified' for r in loc_rows)
        sk = Counter(s for r in loc_rows for s in set(r.get('skills') or ()))
        sal = salary_summary(loc_rows)
        hourly = sum(1 for r in loc_rows if str(r.get('salary_period') or '').lower() in {'hour', 'hourly'})
        locations.append({
            'slug': slug,
            'open': len(loc_rows),
            'share_pct': round((len(loc_rows) / total_open) * 100, 1) if total_open else 0.0,
            'formats': {k: fmts.get(k, 0) for k in WORK_FORMATS},
            'with_salary': int(sal['with_salary']),
            'hourly': hourly,
            'salaries': sal['groups'],
            'top_skills': most_named(sk, 5),
        })
    return {
        'country': country,
        'profession': prof,
        'level': level,
        'source': source,
        'updated': postings.updated(prof),
        'total_open': total_open,
        'min_sample_per_currency': MIN_SAMPLE,
        'top_cities_note': 'Employer city; may include remote jobs based abroad that accept this country.',
        'locations': locations,
    }


@tool
def compare_cities(call: ToolCall) -> dict[str, Any]:
    args = call.args
    raw_cities = args.get('cities')
    raw_list = [raw_cities] if isinstance(raw_cities, str) else list(raw_cities or [])
    explicit_country = resolve_country(args['country']) if args.get('country') else None
    city_targets: list[tuple[str, str]] = []
    for chunk in raw_list:
        for token in str(chunk).replace(';', ',').split(','):
            cleaned = token.strip()
            if not cleaned:
                continue
            city_part = cleaned
            target_country: str | None = None
            if ':' in cleaned:
                head_part, suffix = cleaned.rsplit(':', 1)
                if suffix.strip().upper() in MARKET_CODES:
                    city_part = head_part.strip()
                    target_country = suffix.strip().upper()
            if not city_part:
                continue
            if target_country is not None:
                slug = normalize_city(city_part, target_country) or city_part.lower()
            elif explicit_country is not None:
                target_country = explicit_country
                slug = normalize_city(city_part, target_country) or city_part.lower()
            else:
                kz_slug = normalize_city(city_part, 'KZ')
                ru_slug = normalize_city(city_part, 'RU')
                if kz_slug:
                    slug, target_country = kz_slug, 'KZ'
                elif ru_slug:
                    slug, target_country = ru_slug, 'RU'
                else:
                    slug, target_country = city_part.lower(), 'KZ'
            pair = (slug, target_country)
            if pair not in city_targets:
                city_targets.append(pair)
    if len(city_targets) < 2 or len(city_targets) > 6:
        raise ValueError('Pass between 2 and 6 distinct cities to compare (e.g. ["almaty", "astana"] or ["almaty", "moscow"]).')
    prof = resolve_profession(args.get('profession'))
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    source = resolve_choice(args.get('source'), VACANCY_SOURCES, 'source')

    distinct_countries = list(dict.fromkeys(c for _, c in city_targets))
    country_totals: dict[str, int] = {}
    by_city: dict[tuple[str, str], list[dict]] = {pair: [] for pair in city_targets}
    updated: str | None = None
    for c_code in distinct_countries:
        c_postings = call.get_postings(c_code)
        c_rows = c_postings.open_postings(prof)
        country_totals[c_code] = len(_of_level_and_source(c_rows, c_code, level, source))
        c_upd = c_postings.updated(prof)
        if c_upd and (updated is None or str(c_upd) > str(updated)):
            updated = str(c_upd)
        for r in _of_level_and_source([posting for row in c_rows for posting in every_city(row)], c_code, level, source):
            c_slug = str(r.get('location_city') or '').strip().lower()
            if (c_slug, c_code) in by_city:
                by_city[(c_slug, c_code)].append(r)

    compared_cities = []
    for slug, c_code in city_targets:
        c_rows = by_city[(slug, c_code)]
        c_total = country_totals[c_code]
        fmts = Counter(effective_work_format(r) or 'unspecified' for r in c_rows)
        sk = Counter(s for r in c_rows for s in set(r.get('skills') or ()))
        profs_c = Counter(str(r['profession']) for r in c_rows if r.get('profession'))
        srcs = Counter(str(r.get('source') or 'unknown') for r in c_rows)
        sal = salary_summary(c_rows)
        hourly = sum(1 for r in c_rows if str(r.get('salary_period') or '').lower() in {'hour', 'hourly'})
        compared_cities.append({
            'city': slug,
            'country': c_code,
            'open': len(c_rows),
            'share_pct': round((len(c_rows) / c_total) * 100, 1) if c_total else 0.0,
            'formats': {k: fmts.get(k, 0) for k in WORK_FORMATS},
            'with_salary': int(sal['with_salary']),
            'hourly': hourly,
            'salaries': sal['groups'],
            'sources': translate_sources(dict(srcs), c_code),
            'top_skills': most_named(sk, 5),
            'top_professions': most_named(profs_c, 3),
        })
    return {
        'country': distinct_countries[0] if len(distinct_countries) == 1 else '+'.join(distinct_countries),
        'profession': prof,
        'level': level,
        'source': source,
        'updated': updated,
        'total_open': sum(country_totals[c] for c in distinct_countries),
        'min_sample_per_currency': MIN_SAMPLE,
        'top_cities_note': 'Employer city; may include remote jobs based abroad that accept this country.',
        **city_note({row['city']: row['country'] for row in compared_cities if not row['open']}),
        'cities': compared_cities,
    }


@tool
def profession_trend(call: ToolCall) -> dict[str, Any]:
    args, country, history = call.args, call.country, call.history
    prof = resolve_profession(args.get('profession'))
    if not prof:
        raise ValueError('`profession` is required.')
    days = call.number('days', 30, 7, 90)
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    if days > 30 and not place and not level:
        sh = history.skills_history(prof, days=days, limit=1)
        h = history.get(prof, 30)
        new_by_day = {pt['day'].isoformat(): int(pt.get('new') or 0) for pt in (h.get('series') or [])}
        dates, totals, reconstructed = history_days(sh)
        raw_cf = sh.get('compared_from') or h.get('compared_from')
        updated = sh.get('updated') or h.get('updated')
        counted_since = sh.get('counted_since') or h.get('counted_since')
        hist_series = list(h.get('series') or [])
        series = [{'day': d, 'open': t, 'new': new_by_day.get(d), 'reconstructed': r}
                  for d, t, r in zip(dates, totals, reconstructed)]
    else:
        h = history.get(prof, min(days, 30), place, level)
        hist_series = list(h.get('series') or [])
        dates = [str(iso(pt['day'])) for pt in hist_series]
        totals = [int(pt.get('open') or 0) for pt in hist_series]
        reconstructed = [bool(pt.get('reconstructed')) for pt in hist_series]
        raw_cf = h.get('compared_from')
        updated = h.get('updated')
        counted_since = h.get('counted_since')
        series = [{'day': d, 'open': t, 'new': int(pt.get('new') or 0), 'reconstructed': r}
                  for d, t, r, pt in zip(dates, totals, reconstructed, hist_series)]
    cf_iso, days_counted, comparable_days = comparable_window(dates, reconstructed, raw_cf)
    open_now = totals[-1] if totals else 0
    open_base = totals[dates.index(cf_iso)] if (cf_iso and cf_iso in dates) else None
    insufficient = not enough_history(comparable_days, days) or open_now < MIN_SAMPLE or open_base is None or open_base < MIN_SAMPLE
    change_abs = None if insufficient else (open_now - open_base)  # type: ignore[operator]
    change_pct = None if insufficient else round(((open_now - open_base) / open_base) * 100, 1)  # type: ignore[operator]
    return {
        'country': country,
        'profession': prof,
        'place': place,
        'level': level,
        'days': days,
        'updated': iso(updated),
        'counted_since': iso(counted_since),
        'compared_from': cf_iso,
        'days_counted': days_counted,
        'comparable_days': comparable_days,
        'insufficient_history': insufficient,
        'min_sample': MIN_SAMPLE,
        'open_now': open_now,
        'open_base': open_base,
        'change_abs': change_abs,
        'change_pct': change_pct,
        'new_7d': newly_posted(_open_rows(call, prof, place, level), call.now()),
        'series': series,
    }


@tool
def skill_trend(call: ToolCall) -> dict[str, Any]:
    args, country, history = call.args, call.country, call.history
    skills = parse_skills_arg(args.get('skills'))
    if not skills:
        raise ValueError('Provide at least one skill (e.g. ["python", "sql"]).')
    prof = resolve_profession(args.get('profession'))
    days = call.number('days', 30, 7, 90)
    normalized_filter: list[str] = []
    for raw_skill in skills[:20]:
        canon_set = canonical_skills([raw_skill])
        candidates = sorted(canon_set) if canon_set else [raw_skill.lower()]
        for c in candidates:
            if c not in normalized_filter:
                normalized_filter.append(c)
    sh = history.skills_history(
        prof, days=days, skills_filter=tuple(normalized_filter[:20]), limit=min(20, len(normalized_filter)),
    )
    dates, totals, reconstructed = history_days(sh)
    cf_iso, days_counted, comparable_days = comparable_window(dates, reconstructed, sh.get('compared_from'))
    open_now = totals[-1] if totals else 0
    insufficient = not enough_history(comparable_days, days) or open_now < MIN_SAMPLE
    returned = list(sh.get('skills') or [])
    returned_low = {str(r['skill']).lower() for r in returned}
    items = []
    for row in returned:
        sk_open = int(row.get('open') or 0)
        items.append({
            'skill': str(row['skill']),
            'open_now': sk_open,
            'share_pct': round(float(row.get('share') or 0.0) * 100, 1),
            'change_pp': None if insufficient else round(float(row.get('change') or 0.0) * 100, 1),
            'small_sample': sk_open < MIN_SAMPLE,
            'series': [
                {'day': d, 'open': int(c), 'share_pct': round(float(s_v) * 100, 1)}
                for d, c, s_v, rec in zip(dates, row.get('series') or (), row.get('shares') or (), reconstructed)
                if not rec
            ],
        })
    updated = sh.get('updated')
    counted_since = sh.get('counted_since')
    return {
        'country': country,
        'profession': prof,
        'days': days,
        'updated': iso(updated),
        'counted_since': iso(counted_since),
        'compared_from': cf_iso,
        'days_counted': days_counted,
        'comparable_days': comparable_days,
        'open_now': open_now,
        'insufficient_history': insufficient,
        'min_sample': MIN_SAMPLE,
        'skills': items,
        'not_found': [
            s for s in skills
            if not ((canonical_skills([s]) or {s.lower()}) & returned_low)
        ],
    }


@tool
def rising_skills(call: ToolCall) -> dict[str, Any]:
    args, country, history = call.args, call.country, call.history
    prof = resolve_profession(args.get('profession'))
    days = call.number('days', 30, 7, 90)
    limit = call.number('limit', 5, 1, 15)
    sh = history.skills_history(prof, days=days, limit=20)
    dates, totals, reconstructed = history_days(sh)
    cf_iso, days_counted, comparable_days = comparable_window(dates, reconstructed, sh.get('compared_from'))
    open_now = totals[-1] if totals else 0
    insufficient = not enough_history(comparable_days, days) or open_now < MIN_SAMPLE
    rising: list[dict] = []
    falling: list[dict] = []
    if not insufficient:
        raw_skills = list(sh.get('skills') or [])
        moved = [r for r in raw_skills
                 if abs(float(r.get('change') or 0.0)) >= RISING_MIN_PP and int(r.get('open') or 0) >= MIN_SAMPLE]
        moved.sort(key=lambda r: (-abs(float(r['change'])), -float(r['share']), str(r['skill'])))
        shown = [{**skill, 'change_pp': round(float(r['change']) * 100, 1)} for skill, r in zip(skill_shares(moved), moved)]
        rising = [s for s, r in zip(shown, moved) if float(r['change']) > 0][:limit]
        falling = [s for s, r in zip(shown, moved) if float(r['change']) < 0][:limit]
    updated = sh.get('updated')
    counted_since = sh.get('counted_since')
    return {
        'country': country,
        'profession': prof,
        'days': days,
        'updated': iso(updated),
        'counted_since': iso(counted_since),
        'compared_from': cf_iso,
        'days_counted': days_counted,
        'comparable_days': comparable_days,
        'open_now': open_now,
        'insufficient_history': insufficient,
        'min_sample': MIN_SAMPLE,
        'threshold_pp': round(RISING_MIN_PP * 100, 1),
        'rising': rising,
        'falling': falling,
    }


@tool
def salary_trend(call: ToolCall) -> dict[str, Any]:
    args, analytics = call.args, call.analytics
    prof = resolve_profession(args.get('profession'))
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    raw_cur = args.get('currency')
    cur: str | None = None
    if raw_cur is not None and str(raw_cur).strip():
        cur = str(raw_cur).strip().upper()
        if len(cur) != 3 or not cur.isalpha():
            raise ValueError(f'Invalid currency "{raw_cur}". Pass a 3-letter ISO code like KZT, RUB, USD, EUR.')
    days = call.number('days', 30, 7, 365)
    found = analytics.salaries_history(profession=prof, level=level, currency=cur, days=days)
    if cur and not found['currencies']:
        stated = [row['currency'] for row in analytics.salaries_history(profession=prof, level=level, days=days)['currencies']]
        found = {**found, 'note': f'No open vacancy here states a salary in {cur}. Stated: {", ".join(stated) or "none"}.'}
    return found


@tool
def market_breakdown_trend(call: ToolCall) -> dict[str, Any]:
    args, analytics = call.args, call.analytics
    dim = resolve_choice(args.get('dimension'), BREAKDOWN_DIMENSIONS, 'dimension')
    if not dim:
        raise ValueError(f'`dimension` is required. Allowed: {", ".join(BREAKDOWN_DIMENSIONS)}.')
    prof = resolve_profession(args.get('profession'))
    days = call.number('days', 30, 7, 365)
    return analytics.breakdown_history(dimension=dim, profession=prof, days=days)


@tool
def hiring_velocity(call: ToolCall) -> dict[str, Any]:
    args, analytics = call.args, call.analytics
    prof = resolve_profession(args.get('profession'))
    days = call.number('days', 30, 7, 365)
    return {
        **analytics.metrics_history(profession=prof, days=days),
        'new_note': 'new and total_new: first seen on each day, also those that have closed since. new_7d of the other tools counts '
                    'only the ones still open, so it is smaller.',
    }


@tool
def top_companies_weekly(call: ToolCall) -> dict[str, Any]:
    analytics = call.analytics
    weeks = call.number('weeks', 8, 1, 52)
    limit = call.number('limit', 15, 1, 50)
    found = analytics.companies_weekly(weeks=weeks, limit=limit)
    open_now = call.postings.cached_view('employers_open', employers_open)
    return {
        **found,
        'open_note': 'open_now: open today, as in top_companies. latest_open, previous_open and series: listed at any time of the '
                     'week, so with the vacancies that have closed since.',
        'companies': [{**row, 'open_now': open_now.get(employer_key(row['company']), 0)} for row in found['companies']],
    }


@tool
def what_if_skills(call: ToolCall) -> dict[str, Any]:
    args, country, postings = call.args, call.country, call.postings
    base_skills = parse_skills_arg(args.get('skills'))
    add_skills = parse_skills_arg(args.get('add_skills'))
    if not base_skills or not add_skills:
        raise ValueError('Both `skills` and `add_skills` are required.')
    base_low = {s.lower() for s in base_skills}
    already_have = [s for s in add_skills if s.lower() in base_low]
    effective_add = [s for s in add_skills if s.lower() not in base_low]
    combined = [*base_skills, *effective_add]
    profs = resolve_professions(args.get('profession'))
    place = resolve_place(args.get('place'), country)
    level = resolve_choice(args.get('level'), VACANCY_LEVELS, 'level')
    work_format = resolve_choice(args.get('work_format'), WORK_FORMATS, 'work_format')
    elig = resolve_choice(args.get('eligibility'), eligibility_values(country), 'eligibility')
    city = resolve_city(args.get('city'), country)
    missing_max = call.number('missing_max', 1, 0, 3)
    limit = call.number('limit', 10, 1, 20)

    targets = _targets(profs)
    before = {'all': 0, 'exact': 0, 'missing_1': 0, 'missing_2_3': 0, 'ready': 0, 'matched': 0}
    after = {'all': 0, 'exact': 0, 'missing_1': 0, 'missing_2_3': 0, 'ready': 0, 'matched': 0}
    added = known_skills(combined) - known_skills(base_skills)
    after_items: list[dict] = []
    updated = None

    for target_prof in targets:
        b = postings.match(
            base_skills, target_prof, place, level, 0, 1,
            city=city, work_format=work_format, eligibility_filter=elig,
            sort='fit', missing_max=missing_max,
        )
        a = postings.match(
            combined, target_prof, place, level, 0, limit,
            city=city, work_format=work_format, eligibility_filter=elig,
            sort='fit', missing_max=missing_max, unlocked_by=added,
        )
        updated = updated or a.get('updated')
        for acc, res in ((before, b), (after, a)):
            c = res.get('counts') or {}
            acc['all'] += int(c.get('all') or 0)
            acc['exact'] += int(c.get('exact') or 0)
            acc['missing_1'] += int(c.get('one') or 0)
            acc['missing_2_3'] += int(c.get('almost') or 0)
            acc['ready'] += int(c.get('exact') or 0) + (int(c.get('one') or 0) if missing_max else 0)  # as `matched`: no more missing than asked
            acc['matched'] += int(res.get('total') or 0)
        after_items.extend(a.get('items') or [])

    after_items.sort(key=lambda it: (len(it.get('missing_skills') or []), -len(it.get('matched_skills') or [])))
    unlocked = [compact_vacancy(it, country) for it in after_items[:limit]]
    return {
        'country': country,
        'updated': updated,
        'professions': profs,
        'base_skills': base_skills,
        'added_skills': effective_add,
        'already_have': already_have,
        **unrecognized([*base_skills, *effective_add]),
        **city_note({city: country} if city else {}, after['all']),
        'missing_max': missing_max,
        'before': before,
        'after': after,
        'delta': {
            'exact': after['exact'] - before['exact'],
            'ready': after['ready'] - before['ready'],
            'matched': after['matched'] - before['matched'],
        },
        'unlocked_count_shown': len(unlocked),
        'unlocked_vacancies': unlocked,
    }


_TOOL_PROPS: dict[str, tuple[str, ...]] = {
    entry['name']: tuple(entry['inputSchema'].get('properties', {}).keys()) for entry in MCP_TOOLS
}


def _check_arguments(name: str, args: dict[str, Any]) -> None:
    allowed = _TOOL_PROPS.get(name, ())
    unknown = [key for key in args if key not in allowed]
    if not unknown:
        return
    bad = unknown[0]
    close = get_close_matches(str(bad), allowed, n=3, cutoff=0.6)
    if len(close) == 1:
        hint = f' Did you mean "{close[0]}"?'
    elif close:
        hint = f' Did you mean: {", ".join(close)}?'
    else:
        hint = f' Allowed: {", ".join(allowed) or "none"}.'
    raise ValueError(f'Unknown argument "{bad}".{hint}')


def execute_tool(
    name: str,
    args: dict[str, Any],
    *,
    get_history: Callable[[str], MarketHistory],
    get_postings: Callable[[str], MarketVacancies],
    get_analytics: Callable[[str], MarketAnalytics] | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict[str, Any]:
    """Execute one read-only MCP market tool against in-process cached services."""
    if name not in TOOLS:
        raise KeyError(f'Unknown tool: {name}')
    _check_arguments(name, args)
    call = ToolCall(args, get_history, get_postings, get_analytics, now_fn)
    answer = TOOLS[name](call)
    return {**answer, 'adjusted': call.adjusted} if call.adjusted else answer
