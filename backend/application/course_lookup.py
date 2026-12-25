"""Courses for one skill without loading the course catalog on the request path.

Loading the catalog takes about a minute and a half on the free instance, longer than a visitor waits for an
assistant answer. Courses come from careerflow.skill_courses; when a skill is missing there, the catalog is used
only if it is already in memory, otherwise the courses are found in the background and the answer has none.
"""
from typing import Any

from infrastructure import content_store

OTHER_LANGUAGES = {'en': ('ru',), 'ru': ('en',), 'kk': ('ru', 'en')}


SHOWN = ('title', 'platform', 'language', 'level', 'hours', 'access')


def not_paid(found: dict[str, list]) -> dict[str, list[dict]]:
    return {skill: [course for course in courses or [] if course.get('price_type') != 'paid'] for skill, courses in found.items()}


def fill_from_other_languages(skills: list[str], found: dict[str, list[dict]], lang: str) -> dict[str, list[dict]]:
    """`found` with the stored courses of the other languages for the skills it has none for: one to learn from beats none."""
    filled = dict(found)
    for other in OTHER_LANGUAGES.get(lang, ()):
        lacking = [skill for skill in skills if not filled.get(skill)]
        if not lacking:
            break
        filled.update({skill: courses for skill, courses in not_paid(content_store.get_skill_courses(lacking, other) or {}).items() if courses})
    return filled


def free_courses(skill: str, lang: str) -> list[dict]:
    """The free courses of the weekly refresh for the page of a skill: in the reader's language, or in the first other
    language that has one. The catalog is never loaded for them."""
    for language in (lang, *OTHER_LANGUAGES.get(lang, ())):
        stored = (content_store.get_skill_courses([skill], language) or {}).get(skill) or []
        found = [{**{name: course.get(name) for name in SHOWN}, 'url': course['course_url']} for course in stored
                 if course.get('price_type') == 'free' and str(course.get('course_url') or '').startswith('https://')]
        if found:
            return found[:3]
    return []


class StoredCourses:
    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime

    def find_courses(self, skill: str, lang: str = 'en') -> list[dict]:
        stored = content_store.get_skill_courses([skill], lang)
        if stored and skill in stored:
            if stored[skill]:
                return stored[skill]
            # No course in the reader's language: one in another language beats none.
            for other in OTHER_LANGUAGES.get(lang, ()):
                found = content_store.get_skill_courses([skill], other) or {}
                if found.get(skill):
                    return found[skill]
            return []
        finder = self.runtime.instances.get('course_finder')
        if finder is not None:
            return finder.find_courses(skill, lang)
        self.runtime.fill_courses_in_background([skill], lang, store=stored is not None)
        return []
