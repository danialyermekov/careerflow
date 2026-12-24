"""Per-application lazy runtime dependencies, with per-service serialized first loading."""
import logging
from collections.abc import Callable
from importlib import import_module
from threading import Lock, Thread
from typing import Any

logger = logging.getLogger(__name__)


class Runtime:
    def __init__(self) -> None:
        self.instances: dict[str, Any] = {}
        self._lock = Lock()
        self._service_locks: dict[str, Lock] = {}
        self._warm_up_thread: Thread | None = None
        self.skill_courses_retry_at: float = 0.0
        self._pending_courses: set[tuple[str, str]] = set()
        # (profession, country) -> the open postings the market pages keep in memory; None: read from the database
        self.open_postings: Callable[[str | None, str], list] | None = None
        self.warm_up_last: Callable[[], None] | None = None  # runs at the end of the warm-up

    def get(self, name: str) -> Any:
        if name in self.instances:
            return self.instances[name]
        factories = {
            'demand': ('infrastructure.ml.demand', 'DemandService'),
            'skill_matcher': ('infrastructure.ml.skill_matcher', 'SkillMatcherService'),
            'course_finder': ('infrastructure.ml.course_finder', 'CourseFinderService'),
            'llm': ('infrastructure.llm', 'LLMService'),
            'market': ('application.market_profiles', 'MarketProfiles'),
        }
        with self._lock:
            if name in self.instances:
                return self.instances[name]
            module, class_name = factories[name]
            service_lock = self._service_locks.setdefault(name, Lock())
        with service_lock:
            if name not in self.instances:
                self.instances[name] = getattr(import_module(module), class_name)()
            return self.instances[name]

    def profiles(self, country: str = 'KZ') -> Any:
        """The profession profiles of a market (MarketProfiles). Kazakhstan's are primed at start; another market's are
        built at the first request for them, from the postings the market pages already keep in memory."""
        if country == 'KZ':
            return self.get('market')
        from application.market_profiles import MarketProfiles, _load_recent
        with self._lock:
            return self.instances.setdefault(f'market:{country}', MarketProfiles(
                lambda: self.open_postings(None, country) if self.open_postings is not None else _load_recent(country)))

    def fill_courses_in_background(self, skills: list[str], lang: str, store: bool) -> Thread | None:
        """Find courses for `skills` off the request path; loading the course catalog takes seconds on a small host.

        With `store`, the courses are written to careerflow.skill_courses so later requests read them. Skills already
        being filled are skipped. Returns the thread, or None when there was nothing new to fill."""
        with self._lock:
            todo = [skill for skill in dict.fromkeys(skills) if (skill, lang) not in self._pending_courses]
            self._pending_courses.update((skill, lang) for skill in todo)
        if not todo:
            return None

        def fill() -> None:
            try:
                finder = self.get('course_finder')
                found = [(skill, lang, finder.find_courses(skill, lang)) for skill in todo]
                if store:
                    from infrastructure import content_store
                    content_store.upsert_skill_courses(found, keep_existing=True)
            except Exception:
                logger.exception('Background course lookup failed')
            finally:
                with self._lock:
                    self._pending_courses.difference_update((skill, lang) for skill in todo)

        thread = Thread(target=fill, name='course-fill', daemon=True)
        thread.start()
        return thread

    def warm_up_in_background(self) -> Thread:
        """Prime live market profiles, then the course catalog, off the request path; legacy 2023 models stay lazy.

        The catalog goes after the profiles: it takes seconds on a small host, and the first course request would wait
        for it. `warm_up_last` (the market pages) follows."""
        def load() -> None:
            self.get('llm')
            market = self.get('market')
            if market is not None:
                market.get()
            self.get('course_finder')
            if self.warm_up_last is not None:
                self.warm_up_last()

        thread = Thread(target=load, name='runtime-warm-up', daemon=True)
        self._warm_up_thread = thread
        thread.start()
        return thread
