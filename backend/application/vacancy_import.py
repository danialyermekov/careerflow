"""A vacancy read from the link a user pasted into the application tracker: title, company, description, skills
and publication date, for the user to check before saving.

hh.kz postings come from hh's API (they need HH_ACCESS_TOKEN on the server) or from CareerFlow's own copy; other
sites from the schema.org JobPosting most job boards put in their pages, else from the page title. How many people
applied is not read: job boards do not publish it in a form a page or API exposes.
"""
import html
import json
import re
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import urlsplit

from infrastructure.web_page import PageError
from ingestion.classify import extract_skills, profession_for_title

DESCRIPTION_MAX = 8000
HH_URL = re.compile(r'^https?://(?:[\w-]+\.)*(?:hh\.(?:kz|ru|uz)|headhunter\.(?:ge|kg))/vacancy/(\d+)', re.I)
# Bounded and never across a '<': the page is a stranger's, and an open-ended pattern takes hours on '<meta<meta<meta'.
_LD = re.compile(r'<script\b[^<>]{0,500}?type=["\']application/ld\+json["\'][^<>]{0,500}>', re.I)
_SCRIPT_END = re.compile(r'</script>', re.I)
_META = r'<meta\b[^<>]{{0,300}}?(?:property|name)=["\']{}["\'][^<>]{{0,300}}?content=(?:"([^"]{{0,3000}})"|\'([^\']{{0,3000}})\')'
_TITLE = re.compile(r'<title\b[^<>]{0,300}>([^<]{0,1000})', re.I)
_BREAK = re.compile(r'<\s*(?:br|/p|/div|/h[1-6]|/tr|/ul|/ol)\b[^<>]*>', re.I)
_ITEM = re.compile(r'<\s*li\b[^<>]*>', re.I)
_TAGS = re.compile(r'<[^<>]+>')


def _meta_value(pattern: str, page: str) -> str | None:
    match = re.search(_META.format(pattern), page, re.I)
    if not match:
        return None
    return match.group(1) if match.group(1) is not None else match.group(2)


def text_of(markup: str | None, limit: int = DESCRIPTION_MAX) -> str:
    """Readable text of an HTML fragment, with its paragraphs and list items kept on their own lines."""
    decoded = html.unescape(markup or '')
    text = _TAGS.sub(' ', _ITEM.sub('\n• ', _BREAK.sub('\n', decoded)))
    lines = [' '.join(html.unescape(line).split()) for line in text.split('\n')]
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return text[:limit].rstrip()


def _date(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip().replace('Z', '+00:00')
    value = re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', value)  # hh writes +0500
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _postings(node) -> list[dict]:
    if isinstance(node, list):
        return [item for entry in node for item in _postings(entry)]
    if not isinstance(node, dict):
        return []
    kinds = node.get('@type')
    kinds = kinds if isinstance(kinds, list) else [kinds]
    found = [node] if 'JobPosting' in kinds else []
    return found + _postings(node.get('@graph') or [])


def _name(value) -> str | None:
    if isinstance(value, dict):
        value = value.get('name')
    if isinstance(value, list):
        value = next((item for item in value if isinstance(item, str)), None)
    return ' '.join(html.unescape(value).split()) if isinstance(value, str) and value.strip() else None


def _ld_blocks(page: str):
    start = _LD.search(page)
    while start and (end := _SCRIPT_END.search(page, start.end())):
        yield page[start.end():end.start()]
        start = _LD.search(page, end.end())


def from_page(page: str) -> dict | None:
    """The JobPosting of a page, else its title alone; None for a page with neither."""
    for block in _ld_blocks(page):
        try:
            data = json.loads(html.unescape(block) if '&quot;' in block[:200] else block, strict=False)
            postings = _postings(data)
        except (ValueError, RecursionError):
            continue
        for posting in postings:
            title = (_name(posting.get('title')) or '')[:300]
            if not title:
                continue
            description = text_of(posting.get('description'))
            listed = posting.get('skills')
            listed = ', '.join(item for item in listed if isinstance(item, str)) if isinstance(listed, list) else listed
            return {'title': title, 'company': _name(posting.get('hiringOrganization')), 'description': description or None,
                    'published_at': _date(posting.get('datePosted')),
                    'skills': list(extract_skills(title, description, listed[:DESCRIPTION_MAX] if isinstance(listed, str) else None))}
    raw_title = _meta_value('og:title', page)
    if raw_title is None:
        match = _TITLE.search(page)
        raw_title = match.group(1) if match else None
    title = (_name(raw_title) or '')[:300] if raw_title is not None else None
    if not title:
        return None
    raw_desc = _meta_value('og:description', page)
    if raw_desc is None:
        raw_desc = _meta_value('description', page)
    description = text_of(raw_desc) if raw_desc else ''
    return {'title': title, 'company': None, 'description': description or None, 'published_at': None,
            'skills': list(extract_skills(title, description))}


def from_hh(item: dict) -> dict:
    title = ' '.join(str(item.get('name') or '').split())
    description = text_of(item.get('description'))
    key_skills = ', '.join(str(skill.get('name') or '') for skill in item.get('key_skills') or [])
    return {'title': title, 'company': (item.get('employer') or {}).get('name') or None, 'description': description or None,
            'published_at': _date(item.get('published_at')), 'skills': list(extract_skills(title, description, key_skills))}


def read(url: str, *, stored: Callable[[str, str | None], dict | None], hh: Callable[[str], dict | None],
         page: Callable[[str], tuple[str, str]]) -> dict | None:
    """The vacancy behind `url`, or None when nothing could be read. `stored` finds CareerFlow's copy by the link
    (or the hh id), `hh` reads an hh posting by its id, `page` fetches a page and raises PageError."""
    match = HH_URL.match(url)
    hh_id = match.group(1) if match else None
    vacancy = stored(url, hh_id)
    detail = None
    if hh_id:
        item = hh(hh_id)
        detail = from_hh(item) if item and item.get('name') else None
    else:
        try:
            url, markup = page(url)
            detail = from_page(markup)
        except PageError:
            detail = None
    if not detail and not vacancy:
        return None
    result = {'url': url, 'source': None, 'source_id': None, 'title': None, 'company': None, 'description': None,
              'published_at': None, 'skills': [], **(detail or {})}
    if vacancy:
        result.update(source=vacancy['source'], source_id=vacancy['source_id'], url=vacancy['url'], title=vacancy['title'],
                      company=vacancy.get('company') or result['company'],
                      description=result['description'] or vacancy.get('description'),
                      published_at=vacancy.get('published_at') or result['published_at'],
                      skills=list(dict.fromkeys([*(vacancy.get('skills') or []), *result['skills']])))
    result['title'] = (result['title'] or '')[:300]
    result['company'] = (result['company'] or '')[:200] or None
    result['profession'] = (vacancy or {}).get('profession') or profession_for_title(result['title'])
    published = result['published_at']
    result['published_at'] = published.isoformat() if isinstance(published, datetime) else None
    result['site'] = urlsplit(result['url']).hostname
    return result
