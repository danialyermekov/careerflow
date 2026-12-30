"""Public pages of cities: how many IT vacancies a city has, who is wanted there, what they pay and how they work.

Postings that name the city are counted, as in the city filter of the market page and in the daily history: for a remote job
that is its employer's city. Remote work for a company elsewhere is on the market page. A city belongs to one
market. The list is fixed, because the site's pages are built before any vacancy is read (frontend/src/data/cityPages.js holds
the same one; tests/test_city_pages.py compares them): the regional centres of Kazakhstan and the largest IT cities of Russia.
"""
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime, timezone

from application.profession_pages import market_salary, newly_posted, profession_slug, salaries_by_level, salary_summary
from domain.postings import CITY_TABLES, distinct_postings, effective_work_format, every_city, in_city, is_junior, normalize_city

# slug: its name in English, Russian and Kazakh
CITY_PAGES: dict[str, dict[str, tuple[str, str, str]]] = {
    'KZ': {
        'almaty': ('Almaty', 'Алматы', 'Алматы'), 'astana': ('Astana', 'Астана', 'Астана'),
        'shymkent': ('Shymkent', 'Шымкент', 'Шымкент'), 'karaganda': ('Karaganda', 'Караганда', 'Қарағанды'),
        'aktobe': ('Aktobe', 'Актобе', 'Ақтөбе'), 'atyrau': ('Atyrau', 'Атырау', 'Атырау'), 'aktau': ('Aktau', 'Актау', 'Ақтау'),
        'pavlodar': ('Pavlodar', 'Павлодар', 'Павлодар'), 'oskemen': ('Oskemen', 'Усть-Каменогорск', 'Өскемен'),
        'kostanay': ('Kostanay', 'Костанай', 'Қостанай'), 'semey': ('Semey', 'Семей', 'Семей'), 'oral': ('Oral', 'Уральск', 'Орал'),
        'taraz': ('Taraz', 'Тараз', 'Тараз'), 'petropavl': ('Petropavl', 'Петропавловск', 'Петропавл'),
        'kokshetau': ('Kokshetau', 'Кокшетау', 'Көкшетау'), 'kyzylorda': ('Kyzylorda', 'Кызылорда', 'Қызылорда'),
        'taldykorgan': ('Taldykorgan', 'Талдыкорган', 'Талдықорған'), 'turkestan': ('Turkestan', 'Туркестан', 'Түркістан'),
        'zhezkazgan': ('Zhezkazgan', 'Жезказган', 'Жезқазған'), 'konaev': ('Konaev', 'Конаев', 'Қонаев'),
    },
    'RU': {
        'moscow': ('Moscow', 'Москва', 'Мәскеу'), 'saint-petersburg': ('Saint Petersburg', 'Санкт-Петербург', 'Санкт-Петербор'),
        'novosibirsk': ('Novosibirsk', 'Новосибирск', 'Новосібір'), 'yekaterinburg': ('Yekaterinburg', 'Екатеринбург', 'Екатеринбург'),
        'kazan': ('Kazan', 'Казань', 'Қазан'), 'nizhny-novgorod': ('Nizhny Novgorod', 'Нижний Новгород', 'Төменгі Новгород'),
        'krasnodar': ('Krasnodar', 'Краснодар', 'Краснодар'), 'samara': ('Samara', 'Самара', 'Самара'),
        'rostov-on-don': ('Rostov-on-Don', 'Ростов-на-Дону', 'Дондағы Ростов'), 'chelyabinsk': ('Chelyabinsk', 'Челябинск', 'Челябі'),
        'ufa': ('Ufa', 'Уфа', 'Уфа'), 'perm': ('Perm', 'Пермь', 'Пермь'), 'voronezh': ('Voronezh', 'Воронеж', 'Воронеж'),
        'krasnoyarsk': ('Krasnoyarsk', 'Красноярск', 'Красноярск'), 'omsk': ('Omsk', 'Омск', 'Омбы'),
        'tomsk': ('Tomsk', 'Томск', 'Томск'), 'tyumen': ('Tyumen', 'Тюмень', 'Түмен'), 'saratov': ('Saratov', 'Саратов', 'Саратов'),
        'volgograd': ('Volgograd', 'Волгоград', 'Волгоград'), 'innopolis': ('Innopolis', 'Иннополис', 'Иннополис'),
        'kaliningrad': ('Kaliningrad', 'Калининград', 'Калининград'),
    },
}
MARKET_OF_CITY = {slug: country for country, cities in CITY_PAGES.items() for slug in cities}
FORMATS = ('office', 'hybrid', 'remote')
LISTED = 12


def resolve_page_city(raw: str) -> str | None:
    """The slug of a city that has a page, by its name in any of the languages or by the slug itself."""
    slug = raw.strip().lower()
    if slug in MARKET_OF_CITY:
        return slug
    return next((found for country in CITY_PAGES if (found := normalize_city(raw, country)) in CITY_PAGES[country]), None)


def city_name(slug: str, lang: str) -> str:
    return CITY_PAGES[MARKET_OF_CITY[slug]][slug][{'en': 0, 'ru': 1, 'kk': 2}[lang]]


_CITIES = {country: frozenset(table.values()) for country, table in CITY_TABLES.items()}


def is_local(row: dict, country: str) -> bool:
    """Located in the country, or in a city of it when the posting names no country, as hh's remote ones do not."""
    located = row.get('location_country')
    return located == country or (not located and row.get('location_city') in _CITIES[country])


def _local(rows: Iterable[dict], country: str) -> list[dict]:
    return [row for row in rows if is_local(row, country)]


def city_postings(rows: Iterable[dict], city: str) -> list[dict]:
    """The postings located in a city with a page, out of its market's."""
    return _local(in_city(distinct_postings(rows), city), MARKET_OF_CITY[city])


def _local_jobs(postings: Iterable[dict], country: str) -> list[dict]:
    """Every job open somewhere in the country, once, by its newest posting there."""
    return [found[0] for row in postings if (found := _local(every_city(row), country))]


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def cities_overview(rows: Iterable[dict], country: str) -> dict:
    """Every city with a page: how many of the country's open postings are there, for whom and for how much, the largest first."""
    postings = distinct_postings(rows)
    local = _local_jobs(postings, country)
    located: dict[str | None, list[dict]] = defaultdict(list)
    for row in postings:
        for posting in _local(every_city(row), country):
            located[posting.get('location_city')].append(posting)
    items = [{'city': slug, 'open': len(mine := located[slug]), 'share': _share(len(mine), len(local)), 'junior': sum(map(is_junior, mine)),
              'profession': min(Counter(row['profession'] for row in mine).items(), key=lambda pair: (-pair[1], pair[0]), default=(None, 0))[0],
              'salary': market_salary(mine, country)} for slug in CITY_PAGES[country]]
    return {'total': len(local), 'items': sorted(items, key=lambda item: (-item['open'], item['city']))}


def city_overview(rows: Iterable[dict], city: str, now: datetime | None = None) -> dict:
    """The open postings located in `city`. Shares of professions and skills are of the city's own postings; `country_salary` is
    the same median over the whole country, to compare with. Reposts count once, as in the daily history."""
    country = MARKET_OF_CITY[city]
    local, mine = _local_jobs(distinct_postings(rows), country), city_postings(rows, city)
    latest = now or max((row['last_seen_at'] for row in local), default=datetime.now(timezone.utc))
    formats = Counter(effective_work_format(row) for row in mine)
    professions = Counter(row['profession'] for row in mine)
    skills = Counter(skill for row in mine for skill in set(row.get('skills') or ()))
    return {
        'city': city, 'total': len(local), 'share': _share(len(mine), len(local)),
        'new_7d': newly_posted(mine, latest), 'junior': sum(map(is_junior, mine)),
        'formats': [{'format': name, 'open': formats[name], 'share': _share(formats[name], len(mine))} for name in FORMATS],
        'professions': [{'profession': name, 'slug': profession_slug(name), 'open': count, 'share': _share(count, len(mine))}
                        for name, count in sorted(professions.items(), key=lambda pair: (-pair[1], pair[0]))[:LISTED]],
        'skills': [{'skill': name, 'open': count, 'share': _share(count, len(mine))}
                   for name, count in sorted(skills.items(), key=lambda pair: (-pair[1], pair[0]))[:LISTED]],
        'country_salary': market_salary(local, country),
        **salary_summary(mine), 'levels': salaries_by_level(mine),
    }


EVERY_CITY_SINCE = '2026-12-25'


def city_days(history: dict, city: str) -> dict | None:
    """The city's daily count out of the history by city (market_analytics.build_breakdown_history); None without a count for the
    last day. Until 25 December 2026 the collector named only the largest cities of a day and put the rest together as `other`:
    on such a day a city that is not named is unknown, not empty, so the day is left out."""
    series = {row['value']: row['series'] for row in history['segments']}
    if city not in series:
        return None
    folded = series.get('other') or [0] * len(history['dates'])
    days = [{'day': day, 'open': count, 'reconstructed': rebuilt}
            for day, count, rebuilt, other in zip(history['dates'], series[city], history['reconstructed'], folded, strict=True)
            if count or not other or str(day) >= EVERY_CITY_SINCE]
    if not days or days[-1]['day'] != history['dates'][-1]:
        return None
    return {'counted_since': history['counted_since'], 'notes': [note for note in history['notes'] if note['day'] > days[0]['day']], 'series': days}
