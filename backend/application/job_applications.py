"""Application tracker: the vacancies a user applied to, how far each got, and what the rejections had in common.

A rejection seldom says why. The tracker compares the skills each rejected posting required with the skills of the
user's latest analysis and reports the ones missing most often, as a hint for the learning plan, not a cause.
Rejections the user put down to experience, English or another reason are left out of that comparison.
"""
from collections import Counter
from collections.abc import Iterable

from application.vacancy_matches import canonical_skills
from ingestion.classify import extract_skills, profession_for_title

STATUSES = ('applied', 'interview', 'offer', 'rejected', 'no_response')
REASONS = ('skills', 'experience', 'english', 'other', 'unknown')
SKILL_REASONS = {None, 'skills', 'unknown'}  # rejections whose missing skills count
RESPONDED = {'interview', 'offer', 'rejected'}
MISSING_SHOWN = 8


def from_vacancy(vacancy: dict) -> dict:
    """The stored copy of a collected posting."""
    return {'source': vacancy['source'], 'source_id': vacancy['source_id'], 'title': _clip(vacancy['title'], 300),
            'company': _clip(vacancy.get('company'), 200) or None, 'url': vacancy['url'][:2000],
            'profession': vacancy.get('profession'), 'skills': list(dict.fromkeys(vacancy.get('skills') or []))}


def from_entry(title: str, company: str | None, url: str | None, description: str | None = None,
               skills: Iterable[str] = ()) -> dict:
    """A posting the user typed in or added by its link (any site): skills are read from the title, the
    description and the skills the posting lists; the profession from the title."""
    title = _clip(title, 300)
    description = (description or '').strip() or None
    return {'source': None, 'source_id': None, 'title': title, 'company': _clip(company, 200) or None,
            'url': url or None, 'profession': profession_for_title(title), 'description': description,
            'skills': list(extract_skills(title, description, ', '.join(skills)))}


def summary(applications: Iterable[dict], user_skills: Iterable[str]) -> dict:
    """Counts per status, the share of applications that got an answer, and the skills rejected postings asked for
    that the user lacks."""
    items = list(applications)
    counts = Counter(item['status'] for item in items)
    reached = Counter()
    for item in items:  # how far each application got, from its history: an offer also passed an interview
        seen = {event['status'] for event in item.get('history') or []} | {item['status']}
        if 'offer' in seen:  # an application moved straight to an offer still went through an interview
            seen.add('interview')
        reached.update(seen & {'interview', 'offer'})
    answered = sum(1 for item in items if ({event['status'] for event in item.get('history') or []} | {item['status']}) & RESPONDED)
    known = canonical_skills(user_skills)
    rejected = [item for item in items if item['status'] == 'rejected' and item.get('reason') in SKILL_REASONS]
    missing = Counter(skill for item in rejected for skill in dict.fromkeys(item.get('skills') or []) if skill not in known)
    return {
        'total': len(items),
        'by_status': {status: counts.get(status, 0) for status in STATUSES},
        'reached': {'interview': reached['interview'], 'offer': reached['offer']},
        'answer_rate': round(answered / len(items), 3) if items else None,
        'rejections_compared': len(rejected),
        'has_profile_skills': bool(known),
        'missing_in_rejections': [{'skill': skill, 'rejections': count} for skill, count in missing.most_common(MISSING_SHOWN)]
        if known else [],
    }


def _clip(value, limit: int) -> str:
    return ' '.join(str(value or '').split())[:limit]
