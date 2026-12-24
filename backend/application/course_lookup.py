"""Courses for one skill without loading the course catalog on the request path.

Loading the catalog takes about a minute and a half on the free instance, longer than a visitor waits for an
assistant answer. Courses come from careerflow.skill_courses; when a skill is missing there, the catalog is used
only if it is already in memory, otherwise the courses are found in the background and the answer has none.
"""
from typing import Any

from infrastructure import content_store

OTHER_LANGUAGES = {'en': ('ru',), 'ru': ('en',), 'kk': ('ru', 'en')}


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
