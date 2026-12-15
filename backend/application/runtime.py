"""Per-application lazy runtime dependencies, with serialized first loading."""
from importlib import import_module
from threading import Lock, Thread
from typing import Any


class Runtime:
    def __init__(self) -> None:
        self.instances: dict[str, Any] = {}
        self._lock = Lock()

    def get(self, name: str) -> Any:
        factories = {
            'demand': ('infrastructure.ml.demand', 'DemandService'),
            'skill_matcher': ('infrastructure.ml.skill_matcher', 'SkillMatcherService'),
            'course_finder': ('infrastructure.ml.course_finder', 'CourseFinderService'),
            'llm': ('infrastructure.llm', 'LLMService'),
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

        thread = Thread(target=load, name='runtime-warm-up', daemon=True)
        thread.start()
        return thread
