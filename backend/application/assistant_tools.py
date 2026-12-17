"""Tools the career assistant can call while answering.

Read tools run on the server and return live data as JSON: profession profiles and skill demand from
the vacancies of the last 30 days, the closest vacancies to the user's skills, and courses for a skill.

The assistant never changes anything itself. `propose_action` only records a suggestion; the page shows
it as a card, and the action runs when the user presses its button. The model is told the same, so it
does not claim an action is done.

Vacancy titles and company names are third-party text, so they are clipped and passed as data.
"""
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from application.assistant_context import COUNTRY, WINDOW_DAYS, result_skills
from application.market_profiles import ProfessionProfile, fit
from application.vacancy_matches import canonical_skills, match_vacancies
from domain.postings import shareable
from core.logging import log_failure

MAX_JOBS = 5
MAX_COURSES = 3
MAX_FIELD = 120
MAX_ACTION_SKILLS = 8
ACTIONS = ('open_profession', 'open_roadmap', 'compare_professions', 'mark_skills_done')

GUIDE = """
Tools: you can look up live data with tools instead of guessing. Use them when the question needs data
that is not in the context (another profession, a skill's demand, concrete vacancies or courses). Do not
call a tool for something the context already answers.

Actions: when the user asks you to open or show something on the page, or to mark roadmap skills as done,
call propose_action. It does not run the action: a button appears under your answer and the user decides.
So never write that you opened, showed or marked something; say that the button under your answer does it.
Only propose_action creates that button: never write button text or brackets yourself, and never promise
a button without calling it. Never propose an action the user did not ask for or agree to.

Facts about the user's skills and the market come from the context or from tools, never from memory.
"""

REPLY_LANGUAGE = {'en': 'Reply in English.', 'ru': 'Ответь на русском языке.', 'kk': 'Қазақ тілінде жауап бер.'}


def declarations(professions: list[str]) -> list[dict[str, Any]]:
    """Tool definitions in a provider-neutral shape: name, description, JSON schema of the arguments."""
    profession = {'type': 'string', 'enum': professions} if professions else {'type': 'string'}
    skill = {'type': 'string', 'description': 'Canonical skill name in lowercase, e.g. "sql", "docker", "power bi".'}
    return [
        {'name': 'profession_overview',
         'description': 'Live profile of a profession: open vacancies, the skills they require with their share, '
                        "which of them the user has, and the user's skill fit.",
         'parameters': {'type': 'object', 'properties': {'profession': profession}, 'required': ['profession']}},
        {'name': 'find_vacancies',
         'description': "Current vacancies of a profession open to candidates in Kazakhstan that are closest to the user's "
                        'skills, with the required skills the user is missing.',
         'parameters': {'type': 'object', 'properties': {'profession': profession}, 'required': ['profession']}},
        {'name': 'skill_demand',
         'description': 'Which professions require a skill and in what share of their current vacancies.',
         'parameters': {'type': 'object', 'properties': {'skill': skill}, 'required': ['skill']}},
        {'name': 'find_courses',
         'description': 'Courses for a skill from the CareerFlow catalog, best first.',
         'parameters': {'type': 'object', 'properties': {'skill': skill}, 'required': ['skill']}},
        {'name': 'propose_action',
         'description': 'Suggest an action on the page; the user confirms it with a button. open_profession: show a '
                        'profession\'s details. open_roadmap: show the learning roadmap (of a profession, if given). '
                        'compare_professions: show all professions side by side. mark_skills_done: mark roadmap skills '
                        'as learned.',
         'parameters': {'type': 'object', 'properties': {
             'action': {'type': 'string', 'enum': list(ACTIONS)},
             'profession': profession,
             'skills': {'type': 'array', 'items': skill, 'description': 'For mark_skills_done only.'},
         }, 'required': ['action']}},
    ]


class AssistantTools:
    def __init__(self, result: dict, profiles: dict[str, ProfessionProfile] | None, course_finder: Any, lang: str,
                 list_vacancies: Callable[[str], list[dict]] | None = None) -> None:
        self.result = result
        self.profiles = profiles or {}
        self.course_finder = course_finder
        self.lang = lang
        self.known = canonical_skills(result_skills(result))
        self._list_vacancies = list_vacancies or _recent_vacancies
        self.actions: list[dict] = []  # proposed since the last take_actions()
        self.proposed: list[dict] = []  # every proposal of this answer

    @property
    def professions(self) -> list[str]:
        return sorted(self.profiles or self.result.get('final_scores') or {})

    def declarations(self) -> list[dict[str, Any]]:
        return declarations(self.professions)

    def run(self, name: str, arguments: dict | None) -> str:
        """Run one tool call and return its JSON result. Errors become results the model can read."""
        arguments = arguments if isinstance(arguments, dict) else {}
        handler = {'profession_overview': self.profession_overview, 'find_vacancies': self.find_vacancies,
                   'skill_demand': self.skill_demand, 'find_courses': self.find_courses,
                   'propose_action': self.propose_action}.get(name)
        if handler is None:
            return _json({'error': f'unknown tool {name}'})
        try:
            return _json(handler(**{key: value for key, value in arguments.items() if key in _PARAMETERS[name]}))
        except Exception as error:
            log_failure(f'Assistant tool {name}', error)
            return _json({'error': 'the tool failed; answer without this data and say so'})

    def take_actions(self) -> list[dict]:
        actions, self.actions = self.actions, []
        return actions

    def profession_overview(self, profession: str = '') -> dict:
        profile = self.profiles.get(profession)
        if not profile:
            return {'error': 'unknown profession or no live data', 'professions': self.professions}
        return {'profession': profession, 'open_vacancies_30_days': profile.jobs,
                'skill_fit': fit(profile, self.known),
                'required_skills': [{'skill': skill, 'share_of_vacancies': share, 'user_has': skill in self.known}
                                    for skill, share in profile.shares.items()]}

    def find_vacancies(self, profession: str = '') -> dict:
        if profession not in self.professions:
            return {'error': 'unknown profession', 'professions': self.professions}
        data = match_vacancies(self._list_vacancies(profession), self.known)
        jobs = [job for job in data['ready'] + data['almost'] if job['matched_skills'] and shareable(job)][:MAX_JOBS]
        return {'profession': profession, 'open_vacancies': data['total'],
                'closest': [{'title': _clip(job.get('title')), 'company': _clip(job.get('company')), 'url': job.get('url'),
                             'seniority': job.get('seniority'), 'missing_skills': job['missing_skills'],
                             'nice_to_have': job.get('nice_skills') or []} for job in jobs]}

    def skill_demand(self, skill: str = '') -> dict:
        name = _skill(skill)
        rows = [{'profession': profile.name, 'share_of_vacancies': profile.shares[name], 'vacancies': profile.jobs}
                for profile in self.profiles.values() if name in profile.shares]
        minor = sorted(profile.name for profile in self.profiles.values() if name in profile.related and name not in profile.shares)
        return {'skill': name, 'user_has': name in self.known,
                'required_by': sorted(rows, key=lambda row: -row['share_of_vacancies']),
                'also_asked_in_a_few_vacancies_of': minor}

    def find_courses(self, skill: str = '') -> dict:
        name = _skill(skill)
        courses = self.course_finder.find_courses(name, self.lang)[:MAX_COURSES] if self.course_finder else []
        return {'skill': name, 'courses': [{key: course.get(key) for key in ('title', 'platform', 'course_url', 'rating', 'level', 'price_type')}
                                           for course in courses]}

    def propose_action(self, action: str = '', profession: str = '', skills: list | None = None) -> dict:
        if action not in ACTIONS:
            return {'error': 'unknown action', 'actions': list(ACTIONS)}
        proposal: dict[str, Any] = {'action': action}
        if profession:
            if profession not in self.professions:
                return {'error': 'unknown profession', 'professions': self.professions}
            proposal['profession'] = profession
        elif action == 'open_profession':
            return {'error': 'open_profession needs a profession'}
        if action == 'mark_skills_done':
            names = list(dict.fromkeys(_skill(item) for item in skills or [] if isinstance(item, str) and item.strip()))
            if not names:
                return {'error': 'mark_skills_done needs skills'}
            proposal['skills'] = names[:MAX_ACTION_SKILLS]
        if proposal in self.proposed:
            return {'status': 'already proposed'}
        self.proposed.append(proposal)
        self.actions.append(proposal)
        return {'status': 'not done yet: a button under your answer lets the user do it',
                'note': 'Do not write that it is done; tell the user to press the button below.'}


_PARAMETERS = {'profession_overview': {'profession'}, 'find_vacancies': {'profession'}, 'skill_demand': {'skill'},
               'find_courses': {'skill'}, 'propose_action': {'action', 'profession', 'skills'}}


def _recent_vacancies(profession: str) -> list[dict]:
    from infrastructure import database
    return database.list_recent_vacancies(profession, COUNTRY, database.now() - timedelta(days=WINDOW_DAYS))


def _skill(value: Any) -> str:
    text = str(value or '').strip().lower()[:60]
    canonical = canonical_skills([text])
    return min(canonical) if len(canonical) == 1 else text


def _clip(value: Any) -> str:
    return ' '.join(str(value or '').split())[:MAX_FIELD]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
