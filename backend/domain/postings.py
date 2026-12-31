"""Which collected vacancies count as current demand.

Two kinds of posting inflate demand without being real openings:
- stale postings, published long ago and still listed (evergreen "always hiring" ads, forgotten or
  ghost postings). A posting counts while it is at most `STALE_AFTER` old; its age is taken from
  `published_at`, or from `first_seen_at` when the source gives no date.
- reposts and copies: the same company and title in one profession, listed again under a new id or by
  another source. They count once, as the most recently published copy. Titles and company names are
  compared loosely: case, punctuation, Latin and Cyrillic look-alikes ("1C" and "1С"), legal forms and a
  department after the name ("BI Group. BI Service") do not tell two postings apart.

Freshness is decided by day: a posting counts on a day when it was published at most STALE_AFTER days before.
The daily history, the market snapshot and the juniors page use this one rule, so their counts agree.
"""
import re
from collections.abc import Iterable
from copy import copy
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache

STALE_AFTER = timedelta(days=60)

# Days are Kazakhstan's (Almaty and Astana, UTC+5 since March 2024): the nightly collect at 03:50 counts for the day
# that is starting, not for the UTC day that is ending. Every count by day goes through market_day.
MARKET_TZ = timezone(timedelta(hours=5))


def market_day(at: datetime) -> date:
    """The day of `at` in Kazakhstan; a time without a zone is UTC (SQLite drops it)."""
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(MARKET_TZ).date()


def day_start(day: date) -> datetime:
    """The moment `day` starts in Kazakhstan, in UTC (as stored; SQLite compares the text and drops the zone)."""
    return datetime.combine(day, time.min, MARKET_TZ).astimezone(timezone.utc)

# A posting is open to juniors when it asks for no experience (hh.kz), when the source labels it intern or entry
# level, or, without a senior label, when its title says so. About half of the postings carry no label at all;
# they are not counted as junior. hh's "1-3 years" is not junior by itself: it is shown separately.
JUNIOR_LABELS = {'intern', 'entry-level'}
MIDDLE_LABELS = {'mid-level', 'middle'}
SENIOR_LABELS = {'senior', 'manager', 'director'}
LEAD_LABELS = {'manager', 'director', 'lead', 'staff', 'principal'}
WORK_FORMATS = ('office', 'hybrid', 'remote')
VACANCY_LEVELS = ('junior', 'junior-1-3', 'middle', 'senior', 'lead')
JUNIOR_TITLE = re.compile(r'\b(junior|jr\.?|intern(ship)?|trainee|graduate|entry[- ]level)\b|джун|джуниор|стаж[её]р|младш|начинающ',
                          re.IGNORECASE)
MIDDLE_TITLE = re.compile(r'(?<!\w)(?:middle|mid(?:-level)?|мидл\w*)(?!\w)', re.IGNORECASE)
SENIOR_TITLE = re.compile(r'(?<!\w)(?:senior|sr\.?|ведущ\w*|старш\w*|сеньор\w*)(?!\w)', re.IGNORECASE)
LEAD_TITLE = re.compile(r'(?<!\w)(?:lead|team\s*lead|tech\s*lead|principal|staff|head|chief|главн\w*|тимлид\w*|лид)(?!\w)',
                        re.IGNORECASE)

# Canonical lowercase city slugs for Kazakhstan (handles EN, RU, KK, and former names).
CITY_ALIASES: dict[str, str] = {
    'astana': 'astana', 'астана': 'astana', 'nur-sultan': 'astana', 'nursultan': 'astana', 'нур-султан': 'astana',
    'almaty': 'almaty', 'алматы': 'almaty', 'alma-ata': 'almaty', 'алма-ата': 'almaty',
    'shymkent': 'shymkent', 'шымкент': 'shymkent', 'чимкент': 'shymkent',
    'karaganda': 'karaganda', 'karagandy': 'karaganda', 'караганда': 'karaganda', 'қарағанды': 'karaganda',
    'atyrau': 'atyrau', 'атырау': 'atyrau',
    'aktau': 'aktau', 'актау': 'aktau', 'ақтау': 'aktau',
    'aktobe': 'aktobe', 'актобе': 'aktobe', 'ақтөбе': 'aktobe',
    'kostanay': 'kostanay', 'костанай': 'kostanay', 'қостанай': 'kostanay',
    'pavlodar': 'pavlodar', 'павлодар': 'pavlodar',
    'oskemen': 'oskemen', 'ust-kamenogorsk': 'oskemen', 'усть-каменогорск': 'oskemen', 'өскемен': 'oskemen',
    'oral': 'oral', 'uralsk': 'oral', 'уральск': 'oral', 'орал': 'oral',
    'semey': 'semey', 'семей': 'semey', 'семипалатинск': 'semey',
    'taraz': 'taraz', 'тараз': 'taraz',
    'petropavl': 'petropavl', 'petropavlovsk': 'petropavl', 'петропавловск': 'petropavl', 'петропавл': 'petropavl',
    'kokshetau': 'kokshetau', 'кокшетау': 'kokshetau', 'көкшетау': 'kokshetau',
    'kyzylorda': 'kyzylorda', 'кызылорда': 'kyzylorda', 'қызылорда': 'kyzylorda',
    'taldykorgan': 'taldykorgan', 'талдыкорган': 'taldykorgan', 'талдықорған': 'taldykorgan',
    'turkestan': 'turkestan', 'turkistan': 'turkestan', 'туркестан': 'turkestan', 'түркістан': 'turkestan',
    'zhezkazgan': 'zhezkazgan', 'жезказган': 'zhezkazgan', 'жезқазған': 'zhezkazgan',
    'ekibastuz': 'ekibastuz', 'экибастуз': 'ekibastuz', 'екібастұз': 'ekibastuz',
    'temirtau': 'temirtau', 'темиртау': 'temirtau', 'теміртау': 'temirtau',
    'konaev': 'konaev', 'конаев': 'konaev', 'қонаев': 'konaev',
    'kapchagay': 'konaev', 'капчагай': 'konaev', 'капшагай': 'konaev', 'қапшағай': 'konaev',
    'rudny': 'rudny', 'rudnyi': 'rudny', 'рудный': 'rudny',
    'zhanaozen': 'zhanaozen', 'janaozen': 'zhanaozen', 'жанаозен': 'zhanaozen', 'жаңаөзен': 'zhanaozen',
    'balkhash': 'balkhash', 'balqash': 'balkhash', 'балхаш': 'balkhash', 'балқаш': 'balkhash',
    'satpayev': 'satpayev', 'satpaev': 'satpayev', 'сатпаев': 'satpayev', 'сәтбаев': 'satpayev',
    'stepnogorsk': 'stepnogorsk', 'степногорск': 'stepnogorsk',
    'ridder': 'ridder', 'риддер': 'ridder',
}
# Russia's largest IT cities (EN and RU names), for the Russian market collected from hh.ru and freehire.
RU_CITY_ALIASES: dict[str, str] = {
    'moscow': 'moscow', 'москва': 'moscow', 'moskva': 'moscow', 'мск': 'moscow', 'мәскеу': 'moscow',
    'saint petersburg': 'saint-petersburg', 'st. petersburg': 'saint-petersburg', 'st petersburg': 'saint-petersburg',
    'saint-petersburg': 'saint-petersburg', 'санкт-петербург': 'saint-petersburg', 'петербург': 'saint-petersburg',
    'спб': 'saint-petersburg', 'spb': 'saint-petersburg', 'питер': 'saint-petersburg',
    'novosibirsk': 'novosibirsk', 'новосибирск': 'novosibirsk',
    'yekaterinburg': 'yekaterinburg', 'ekaterinburg': 'yekaterinburg', 'екатеринбург': 'yekaterinburg',
    'kazan': 'kazan', 'казань': 'kazan',
    'nizhny novgorod': 'nizhny-novgorod', 'nizhniy novgorod': 'nizhny-novgorod', 'нижний новгород': 'nizhny-novgorod',
    'chelyabinsk': 'chelyabinsk', 'челябинск': 'chelyabinsk',
    'samara': 'samara', 'самара': 'samara',
    'omsk': 'omsk', 'омск': 'omsk',
    'rostov-on-don': 'rostov-on-don', 'rostov-na-donu': 'rostov-on-don', 'ростов-на-дону': 'rostov-on-don',
    'ufa': 'ufa', 'уфа': 'ufa',
    'krasnoyarsk': 'krasnoyarsk', 'красноярск': 'krasnoyarsk',
    'voronezh': 'voronezh', 'воронеж': 'voronezh',
    'perm': 'perm', 'пермь': 'perm',
    'volgograd': 'volgograd', 'волгоград': 'volgograd',
    'krasnodar': 'krasnodar', 'краснодар': 'krasnodar',
    'saratov': 'saratov', 'саратов': 'saratov',
    'tyumen': 'tyumen', 'тюмень': 'tyumen',
    'tomsk': 'tomsk', 'томск': 'tomsk',
    'innopolis': 'innopolis', 'иннополис': 'innopolis',
    'kaliningrad': 'kaliningrad', 'калининград': 'kaliningrad',
    'izhevsk': 'izhevsk', 'ижевск': 'izhevsk',
    'irkutsk': 'irkutsk', 'иркутск': 'irkutsk',
    'vladivostok': 'vladivostok', 'владивосток': 'vladivostok',
    'khabarovsk': 'khabarovsk', 'хабаровск': 'khabarovsk',
    'yaroslavl': 'yaroslavl', 'ярославль': 'yaroslavl',
    'tula': 'tula', 'тула': 'tula',
    'ryazan': 'ryazan', 'рязань': 'ryazan',
    'penza': 'penza', 'пенза': 'penza',
    'ulyanovsk': 'ulyanovsk', 'ульяновск': 'ulyanovsk',
    'barnaul': 'barnaul', 'барнаул': 'barnaul',
    'taganrog': 'taganrog', 'таганрог': 'taganrog',
    'belgorod': 'belgorod', 'белгород': 'belgorod',
    'kaluga': 'kaluga', 'калуга': 'kaluga',
    'tver': 'tver', 'тверь': 'tver',
    'ivanovo': 'ivanovo', 'иваново': 'ivanovo',
    'zelenograd': 'zelenograd', 'зеленоград': 'zelenograd',
    'orenburg': 'orenburg', 'оренбург': 'orenburg',
    'lipetsk': 'lipetsk', 'липецк': 'lipetsk',
    'tolyatti': 'tolyatti', 'togliatti': 'tolyatti', 'тольятти': 'tolyatti',
    'naberezhnye chelny': 'naberezhnye-chelny', 'набережные челны': 'naberezhnye-chelny',
    'cheboksary': 'cheboksary', 'чебоксары': 'cheboksary',
    'kemerovo': 'kemerovo', 'кемерово': 'kemerovo',
    'sochi': 'sochi', 'сочи': 'sochi',
    'stavropol': 'stavropol', 'ставрополь': 'stavropol',
    'astrakhan': 'astrakhan', 'астрахань': 'astrakhan',
    'vladimir': 'vladimir', 'владимир': 'vladimir',
    'smolensk': 'smolensk', 'смоленск': 'smolensk',
    'kirov': 'kirov', 'киров': 'kirov',
    'obninsk': 'obninsk', 'обнинск': 'obninsk',
}
CITY_TABLES = {'KZ': CITY_ALIASES, 'RU': RU_CITY_ALIASES}
_COUNTRY_NAMES = {'kazakhstan', 'казахстан', 'қазақстан', 'kz', 'russia', 'россия', 'рф', 'ru', 'remote', 'удалённо',
                  'удаленно', 'worldwide'}


def normalize_city(raw: str | None, country: str = 'KZ') -> str | None:
    """Normalize a city of `country` (Kazakhstan: EN/RU/KK names, Russia: EN/RU) to a lowercase slug; returns None
    for country-wide/empty values and cities of other countries."""
    aliases = CITY_TABLES.get(country, CITY_ALIASES)
    if not raw:
        return None
    cleaned = ' '.join(str(raw).strip().lower().replace('ё', 'е').split())
    if not cleaned or cleaned in _COUNTRY_NAMES:
        return None
    if cleaned in aliases:
        return aliases[cleaned]
    # Handle strings like "Астана, Казахстан", "Almaty, KZ" or hh's "Киров (Кировская область)".
    first = re.split(r'[,(]', cleaned, maxsplit=1)[0].strip()
    if first in aliases:
        return aliases[first]
    return None


def eligibility(row: dict, country: str) -> str | None:
    """Why a resident of `country` may apply: the country's code in lowercase ('kz', 'ru': the job is in the country),
    'worldwide' (open to every country) or '<code>_listed' (remote, the country is among those the posting accepts).
    None when neither holds."""
    code = country.lower()
    if row.get('location_country') == country:
        return code
    if row.get('worldwide'):
        return 'worldwide'
    if country in (row.get('eligible_countries') or ()):
        return f'{code}_listed'
    return None


MARKETS = ('KZ', 'RU')  # candidate markets the site and the CLI can show
COUNTRY_NAMES = {'KZ': 'Kazakhstan', 'RU': 'Russia'}
MARKET_CURRENCY = {'KZ': 'KZT', 'RU': 'RUB'}  # the currency a market's salary threshold is given in


def eligibility_values(country: str) -> tuple[str, ...]:
    code = country.lower()
    return (code, 'worldwide', f'{code}_listed')


def effective_work_format(row: dict) -> str | None:
    """Return stored `work_format`, falling back to `'remote'` for older rows collected before the column existed."""
    fmt = (row.get('work_format') or '').strip().lower()
    if fmt in WORK_FORMATS:
        return fmt
    if row.get('is_remote'):
        return 'remote'
    return None


# Sources whose terms forbid passing their postings to third-party services (hh.kz's API agreement). Their
# postings are shown on the site with a link and counted in aggregates, but a single posting is never sent to the
# AI assistant's model or to Telegram.
RESTRICTED_SOURCES = frozenset({'hh'})


def shareable(row: dict) -> bool:
    """Whether this posting may be passed on to a third-party service (see RESTRICTED_SOURCES)."""
    return row.get('source') not in RESTRICTED_SOURCES


def posted_at(row: dict) -> datetime:
    return row.get('published_at') or row['first_seen_at']


def is_fresh(row: dict, at: datetime | date) -> bool:
    """Whether the posting still counts on the day of `at`."""
    day = market_day(at) if isinstance(at, datetime) else at
    return market_day(posted_at(row)) >= day - STALE_AFTER


def is_junior(row: dict) -> bool:
    if row.get('experience') == 'none':
        return True
    label = (row.get('seniority') or '').lower()
    if label in JUNIOR_LABELS:
        return True
    if label in SENIOR_LABELS:
        return False
    return bool(JUNIOR_TITLE.search(row.get('title') or ''))


def is_junior_or_early(row: dict) -> bool:
    """Open to juniors, or asks for 1-3 years of experience (hh.kz) without a senior label."""
    if is_junior(row):
        return True
    return row.get('experience') == '1-3' and (row.get('seniority') or '').lower() not in SENIOR_LABELS


def is_lead(row: dict) -> bool:
    label = (row.get('seniority') or '').lower()
    if label in LEAD_LABELS:
        return True
    return bool(LEAD_TITLE.search(row.get('title') or '')) and label not in JUNIOR_LABELS


def is_senior(row: dict) -> bool:
    label = (row.get('seniority') or '').lower()
    if label == 'senior':
        return True
    if label in JUNIOR_LABELS or label in MIDDLE_LABELS:
        return False
    title = row.get('title') or ''
    if SENIOR_TITLE.search(title):
        return True
    return row.get('experience') == '6+' and not is_lead(row)


def is_middle(row: dict) -> bool:
    label = (row.get('seniority') or '').lower()
    if label in MIDDLE_LABELS:
        return True
    if label in JUNIOR_LABELS or label in SENIOR_LABELS or label in LEAD_LABELS:
        return False
    title = row.get('title') or ''
    if MIDDLE_TITLE.search(title):
        return True
    return row.get('experience') == '3-6' and not is_junior(row) and not is_senior(row) and not is_lead(row)


def matches_level(row: dict, level: str) -> bool:
    if level == 'junior':
        return is_junior(row)
    if level == 'junior-1-3':
        return is_junior_or_early(row)
    if level == 'middle':
        return is_middle(row)
    if level == 'senior':
        return is_senior(row)
    if level == 'lead':
        return is_lead(row)
    return False


_LOOK_ALIKES = str.maketrans('асеорхукнвмт', 'aceopxykhbmt')
_COMPANY_STRIP = re.compile(r'\([^)]*\)|[«»"“”]')
_NOT_WORD = re.compile(r'[^\w+#]+')
_LEGAL_FORM = re.compile(r'\b(?:ао|тоо|ооо|оао|зао|ип|кгу|ркп|гу|llp|llc|jsc|inc|ltd|limited|plc|gmbh|тм|tm)\b')
_COMMA_DEPARTMENT = re.compile(r',\s.*$')  # "Beeline, ТМ"
_DOT_DEPARTMENT = re.compile(r'\.\s.*$')  # "Заммлер Казахстан. ИТ Департамент", "BI Group. BI Service"
_DOMAIN_SUFFIX = re.compile(r'\.(?:kz|com|io|ru|org|net|ai|tech|dev)\b', re.IGNORECASE)


def _strip_department(name: str) -> str:
    cleaned = _COMMA_DEPARTMENT.sub('', name.strip())
    match = _DOT_DEPARTMENT.search(cleaned)
    if match:
        prefix = cleaned[:match.start()]
        letters = sum(ch.isalpha() for ch in prefix)
        words = re.findall(r'[^\W\d_]+', prefix)
        if letters >= 4 and words and len(words[-1]) >= 2:
            return prefix
    return cleaned


def _loose(text: str) -> str:
    return ' '.join(_NOT_WORD.sub(' ', text.lower().translate(_LOOK_ALIKES)).split())


@lru_cache(maxsize=4096)
def company_key(company: str | None) -> str:
    name = _COMPANY_STRIP.sub(' ', (company or '').lower())
    name = _strip_department(name)
    return _loose(_LEGAL_FORM.sub(' ', ' '.join(_NOT_WORD.sub(' ', name).split())))


@lru_cache(maxsize=4096)
def company_group_key(company: str | None) -> str:
    """Normalized company key for employer leaderboards: merges legal forms, case and domain suffixes (ТОО Kaspi == Kaspi.kz)."""
    cleaned = _DOMAIN_SUFFIX.sub('', (company or '').strip())
    return company_key(cleaned)


def posting_key(row: dict) -> tuple[str, str, str]:
    return row.get('profession') or '', company_key(row.get('company')), _loose(row.get('title') or '')


class DistinctPostings(list):
    """Postings without reposts, or a part of them. The mark spares every page of the site another pass over the market."""


def distinct_postings(rows: Iterable[dict]) -> list[dict]:
    """One row per (profession, company, title), the most recently published; order of first appearance kept.

    Rows without a company are never merged: their titles alone cannot tell two employers apart. A job open in several cities is
    one job, but every one of them has it: the newest posting of each other city stays with the row as `elsewhere` (`in_city`).
    """
    if isinstance(rows, DistinctPostings):
        return rows
    kept: dict[tuple, dict] = {}
    by_city: dict[tuple, dict[str, dict]] = {}  # of the merged ones
    listed: dict[tuple, datetime] = {}  # when a merged job was first collected in each of its cities
    for index, row in enumerate(rows):
        key = posting_key(row)
        if not key[1]:
            key = ('', '', str(index))
        current = kept.get(key)
        if current is not None:
            for posting in (current, row):
                place = (key, posting.get('location_city'))
                listed[place] = min(listed.get(place) or listed_at(posting), listed_at(posting))
            cities = by_city.setdefault(key, {})
            for posting in (current, row):
                city = posting.get('location_city')
                if city and (city not in cities or _published(posting) > _published(cities[city])):
                    cities[city] = posting
        if current is None or _published(row) > _published(current):
            kept[key] = row
    for key, cities in by_city.items():
        others = tuple(cities[city] for city in sorted(cities) if city != kept[key].get('location_city'))
        if others:
            kept[key] = _with(kept[key], elsewhere=others)
    for (key, city), first in listed.items():
        if kept[key].get('location_city') == city and first < listed_at(kept[key]):
            kept[key] = _with(kept[key], first_listed_at=first)
    return DistinctPostings(kept.values())


def listed_at(row: dict) -> datetime:
    """When the job was first collected: by an older copy of it in the same city, if it had one (`distinct_postings`). A repost
    is not a new job to someone who has seen the first one."""
    at = row.get('first_listed_at') or row['first_seen_at']
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _with(row: dict, **fields) -> dict:
    """A copy: the same row is merged with other postings when another day is counted."""
    if isinstance(row, dict):
        return {**row, **fields}
    twin = copy(row)
    for name, value in fields.items():
        setattr(twin, name, value)
    return twin


def every_city(row: dict) -> tuple[dict, ...]:
    """The posting and, for a job open in several cities, its postings in the others. When only an older copy names the city,
    that one alone: the job is not also somewhere unknown."""
    others = tuple(row.get('elsewhere') or ())
    return (row, *others) if row.get('location_city') or not others else others


def in_city(rows: Iterable[dict], city: str) -> list[dict]:
    """The postings of `rows` in one city, a job open in several cities by its posting there; newest first."""
    found = [posting for row in rows for posting in every_city(row) if posting.get('location_city') == city]
    return sorted(found, key=_published, reverse=True)


def _published(row: dict) -> datetime:
    return row.get('published_at') or row.get('first_seen_at') or datetime.min

def week_change(market: dict) -> int | None:
    """Open vacancies on the last day less those on the first comparable day (market_history.build's
    `compared_from`); None when no two days compare or a source joined this week."""
    series = market.get('series') or []
    if not series or market.get('new_sources'):
        return None
    base = market.get('compared_from')
    if base is None:  # built before compared_from existed: the first counted day
        counted = [point for point in series if not point.get('reconstructed')]
        return counted[-1]['open'] - counted[0]['open'] if len(counted) >= 2 else None
    start = next((point for point in series if point['day'] == base), None)
    return None if start is None or start is series[-1] else series[-1]['open'] - start['open']


def compared_since(market: dict, key: str = 'compared_from') -> date | None:
    """The day changes are counted from when that is later than the window's first day (a source joined or the counting
    rules changed): the change then covers fewer days than the window and must not be called a week's."""
    series, base = market.get('series') or [], market.get(key)
    return base if series and base is not None and base != series[0]['day'] else None
