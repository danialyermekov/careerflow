"""Developers by programming language: "Java Developer", "C++ Developer".

A language is a second level under the professions, not a profession. A posting keeps its profession and also counts
under every language its title names, so "Python/Go developer" is in both, and the languages add up to more than their
professions. When the title names none, the one language among the required skills decides; with several there is no
telling which one the job is about, and the posting stays in its profession only.
"""
import re
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

# The professions whose postings are split. Full-stack, mobile and data jobs name languages too, but are other jobs.
LANGUAGE_PROFESSIONS = ('Backend Developer', 'Software Engineer', 'Embedded Engineer')
# A language with fewer open postings in a market is not offered there: its figures would be noise.
LANGUAGE_MIN_JOBS = 25

# name -> (how titles write it, the skill that names it)
_RULES = {
    'Java Developer': (r'(?<!\w)java(?!\w|[\s-]*script)', 'java'),
    'Python Developer': (r'(?<!\w)(?:python|питон|django|fastapi)', 'python'),
    'Go Developer': (r'(?<![\w-])(?:golang|go(?!\w|[\s-]+(?:to|live|no)\b))', 'go'),
    'C# Developer': (r'(?<!\w)[cс]\s?#|\.net(?!\w)|(?<!\w)dotnet', 'c#'),
    'PHP Developer': (r'(?<!\w)(?:php|рнр|laravel|symfony|drupal|bitrix|битрикс)', 'php'),
    'C++ Developer': (r'(?<!\w)[cс]\s?\+\+', 'c++'),
}
LANGUAGES: tuple[str, ...] = tuple(_RULES)
_TITLES = tuple((name, re.compile(rule, re.IGNORECASE)) for name, (rule, _) in _RULES.items())
_BY_SKILL = {skill: name for name, (_, skill) in _RULES.items()}
# Languages without a page of their own: a posting asking for one of them and Java is not surely a Java job.
_OTHER_SKILLS = frozenset({'kotlin', 'node.js', 'ruby', 'rust', 'scala'})
_OTHER_TITLE = re.compile(r'(?<!\w)(?:kotlin|node(?:\.?js)?|ruby|rust|scala|delphi|perl|abap|javascript|js|typescript|react|angular|vue|sql|1[сc])(?!\w)',
                          re.IGNORECASE)


@lru_cache(maxsize=4096)
def _named(title: str) -> tuple[tuple[str, ...], bool]:
    """The languages a title names, and whether it names another technology instead."""
    return tuple(name for name, pattern in _TITLES if pattern.search(title)), bool(_OTHER_TITLE.search(title))


def languages_of(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The LANGUAGES a posting (profession, title, skills) counts under."""
    profession = row['profession']
    if profession not in LANGUAGE_PROFESSIONS:
        return ()
    named, other = _named(row.get('title') or '')
    if named or other:
        return named
    skills = {str(skill).lower() for skill in row.get('skills') or ()}
    languages = [name for skill, name in _BY_SKILL.items() if skill in skills]
    if len(languages) != 1 or skills & _OTHER_SKILLS:
        return ()
    # A programmer of anything may be asked for some Python, so for them it does not name the job.
    if languages[0] == 'Python Developer' and profession != 'Backend Developer':
        return ()
    return (languages[0],)


def counted_as(row: Mapping[str, Any]) -> tuple[str, ...]:
    """The names a posting is counted under: its profession, then its languages."""
    return (row['profession'], *languages_of(row))


def is_counted_as(row: Mapping[str, Any], name: str | tuple[str, ...]) -> bool:
    """Whether a posting counts under `name`, or under any of several."""
    if isinstance(name, tuple):
        return any(is_counted_as(row, one) for one in name)
    return name in languages_of(row) if name in _RULES else row['profession'] == name


def professions_of(name: str) -> tuple[str, ...]:
    """The stored professions whose postings can count under `name`."""
    return LANGUAGE_PROFESSIONS if name in _RULES else (name,)
