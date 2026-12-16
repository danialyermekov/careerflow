"""Per-application lazy runtime dependencies, with serialized first loading."""
from importlib import import_module
from threading import Lock, Thread
from typing import Any

from application.market_profiles import ROADMAP_TOP


class Runtime:
    def __init__(self) -> None:
        self.instances: dict[str, Any] = {}
        self._lock = Lock()
        self._warm_up_thread: Thread | None = None

    def get(self, name: str) -> Any:
        factories = {
            'demand': ('infrastructure.ml.demand', 'DemandService'),
            'skill_matcher': ('infrastructure.ml.skill_matcher', 'SkillMatcherService'),
            'course_finder': ('infrastructure.ml.course_finder', 'CourseFinderService'),
            'llm': ('infrastructure.llm', 'LLMService'),
            'market': ('application.market_profiles', 'MarketProfiles'),
        }
        with self._lock:
            if name not in self.instances:
                module, class_name = factories[name]
                self.instances[name] = getattr(import_module(module), class_name)()
            return self.instances[name]

    def warm_up_in_background(self) -> Thread:
        """Load the recommendation services off the request path; requests that arrive first just wait."""
        def load() -> None:
            for name in ('skill_matcher', 'demand', 'course_finder'):
                self.get(name)
            market = self.get('market')
            profiles = market.get() if market is not None else None  # the first vacancy read, off the request path too
            # Course lookups take a fraction of a second each and a ranking needs one per missing roadmap skill.
            for skill in sorted({skill for item in (profiles or {}).values() for skill in list(item.shares)[:ROADMAP_TOP]}):
                for lang in ('en', 'ru', 'kk'):
                    self.get('course_finder').find_courses(skill, lang)

        thread = Thread(target=load, name='runtime-warm-up', daemon=True)
        self._warm_up_thread = thread
        thread.start()
        return thread
