"""Per-application lazy runtime dependencies, with per-service serialized first loading."""
from importlib import import_module
from threading import Lock, Thread
from typing import Any


class Runtime:
    def __init__(self) -> None:
        self.instances: dict[str, Any] = {}
        self._lock = Lock()
        self._service_locks: dict[str, Lock] = {}
        self._warm_up_thread: Thread | None = None
        self.skill_courses_retry_at: float = 0.0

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

    def warm_up_in_background(self) -> Thread:
        """Prime live market profiles off the request path; legacy 2023 models and course catalog stay lazy."""
        def load() -> None:
            self.get('llm')
            market = self.get('market')
            if market is not None:
                market.get()

        thread = Thread(target=load, name='runtime-warm-up', daemon=True)
        self._warm_up_thread = thread
        thread.start()
        return thread
