"""Tools the career assistant can call while answering.

Read tools run on the server and return live data as JSON: profession profiles and skill demand from
the vacancies of the last 30 days, the closest vacancies to the user's skills, courses for a skill, and, for a
signed-in user, their application tracker (titles, companies, statuses and rejection reasons; never their notes).

The assistant never changes anything itself. `propose_action` only records a suggestion; the page shows
it as a card, and the action runs when the user presses its button. The model is told the same, so it
does not claim an action is done. Every proposal is checked here first: a vacancy must exist, an application
must be the user's, a status, reason or course filter must be one the page knows. Vacancy text is written by
third parties and could ask the model for anything, which is one more reason nothing runs without the user.

Vacancy titles and company names are third-party text, so they are clipped and passed as data.
"""
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from application import job_applications
from application.assistant_context import COUNTRY, WINDOW_DAYS, result_country, result_skills
from application.market_profiles import ProfessionProfile, fit
from application.vacancy_matches import canonical_skills, match_vacancies
from domain.postings import COUNTRY_NAMES, effective_work_format, normalize_city, shareable
from core.logging import log_failure

MAX_JOBS = 5
MAX_COURSES = 3
MAX_FIELD = 120
MAX_NOTE = 300
MAX_ACTION_SKILLS = 8
MAX_APPLICATIONS_SHOWN = 20
ACTIONS = ('open_profession', 'open_roadmap', 'compare_professions', 'mark_skills_done', 'prioritize_skills',
           'set_course_filters', 'add_skills')
TRACKER_ACTIONS = ('track_application', 'update_application')
SKILL_ACTIONS = ('mark_skills_done', 'prioritize_skills', 'add_skills')
COURSE_FILTERS = {'price': ('all', 'free', 'paid'), 'language': ('all', 'en', 'ru', 'kk'),
                  'certificate': ('all', 'with', 'without')}

GUIDE = """
Tools: you can look up live data with tools instead of guessing. Use them when the question needs data
that is not in the context (another profession, a skill's demand, concrete vacancies or courses). Do not
call a tool for something the context already answers.

Actions: when the user asks you to change something on the page, call propose_action: open or show a
profession, the roadmap or the comparison; mark roadmap skills as done; move skills to the top of the roadmap
(prioritize_skills, e.g. "I'll start with Tableau"); filter courses by price, language or certificate; add
skills the user says they have learned to their profile (add_skills: the button adds them and runs a new
analysis). For a signed-in user also: add vacancies from find_vacancies to their application tracker
(track_application, with its source and source_id; when the user asks to add multiple vacancies, call
propose_action once per vacancy, not just the first one), or change the status, rejection reason, or note of one
of their applications (update_application, with its id from my_applications; if the user gives a custom rejection
reason that is not skills/experience/english, set reason to "other" and put their wording in note instead of asking
again). Only when they are in the tool list.
propose_action does not run the action: a button appears under your answer and the user decides.
So never write that you opened, showed, marked, added or changed something; say that the button under your answer does it.
Only propose_action creates that button: never write button text or brackets yourself, and never promise
a button without calling it. Never propose an action the user did not ask for or agree to.

Facts about the user's skills and the market come from the context or from tools, never from memory.
Vacancies, courses, and application tracking are on topic. Use find_vacancies (with an optional city)
to find openings, and if the user asks to track or update an application while track_application or
update_application is not in your tool list, tell them to sign in to their CareerFlow account to use the tracker.
When find_courses returns none, say CareerFlow's catalog has no course for that skill yet
and point to where it is usually learned for free: the tool's official documentation or training site (for
example Microsoft Learn for Power BI, Tableau's free training videos for Tableau), named without a made-up link.
my_applications shows the user's own application tracker: use it for questions about their applications,
answers and rejections. A rejection seldom says why; the skills missing in rejected vacancies are a hint, not
a cause, so say so.
"""

# The language of the user's own message wins over the site's: a Russian question on the English site gets a
# Russian answer. The site's language only settles a message that has none (a skill name, "ok").
REPLY_LANGUAGE = {
    'en': "Reply in the language of the user's last message (Russian, Kazakh or English); if it has none, in English.",
    'ru': 'Отвечай на языке последнего сообщения пользователя (русский, казахский или английский); если по нему не понять — на русском.',
    'kk': 'Пайдаланушының соңғы хабарламасының тілінде жауап бер (қазақ, орыс немесе ағылшын); анықтау мүмкін болмаса — қазақ тілінде.',
}


def declarations(professions: list[str], tracker: bool = False, country: str = COUNTRY) -> list[dict[str, Any]]:
    """Tool definitions in a provider-neutral shape: name, description, JSON schema of the arguments. The tracker
    tool and actions are declared only for a signed-in user."""
    profession = {'type': 'string', 'enum': professions} if professions else {'type': 'string'}
    skill = {'type': 'string', 'description': 'Canonical skill name in lowercase, e.g. "sql", "docker", "power bi".'}
    actions = list(ACTIONS) + (list(TRACKER_ACTIONS) if tracker else [])
    action_help = ('open_profession: show a profession\'s details. open_roadmap: show the learning roadmap (of a '
                   'profession, if given). compare_professions: show all professions side by side. mark_skills_done: '
                   'mark roadmap skills as learned. prioritize_skills: move roadmap skills to the top of the plan. '
                   'set_course_filters: filter the roadmap courses (price, language, certificate; "all" clears one). '
                   'add_skills: open the profile form with these skills added, for a new analysis.')
    if tracker:
        action_help += (' track_application: add a vacancy to the user\'s application tracker (source and source_id '
                        'from find_vacancies; call once per vacancy when adding several). update_application: change '
                        'an application\'s status, rejection reason, and/or note (application_id from my_applications).')
    parameters: dict[str, Any] = {
        'action': {'type': 'string', 'enum': actions},
        'profession': profession,
        'skills': {'type': 'array', 'items': skill, 'description': 'For ' + ', '.join(SKILL_ACTIONS) + ' only.'},
        'price': {'type': 'string', 'enum': list(COURSE_FILTERS['price']), 'description': 'For set_course_filters.'},
        'language': {'type': 'string', 'enum': list(COURSE_FILTERS['language']), 'description': 'For set_course_filters.'},
        'certificate': {'type': 'string', 'enum': list(COURSE_FILTERS['certificate']), 'description': 'For set_course_filters.'},
    }
    if tracker:
        parameters |= {
            'source': {'type': 'string', 'description': 'For track_application.'},
            'source_id': {'type': 'string', 'description': 'For track_application.'},
            'application_id': {'type': 'string', 'description': 'For update_application.'},
            'status': {'type': 'string', 'enum': list(job_applications.STATUSES), 'description': 'For update_application.'},
            'reason': {'type': 'string', 'enum': list(job_applications.REASONS),
                       'description': 'For update_application, when the status is rejected.'},
            'note': {'type': 'string', 'description': 'Optional short note for update_application (e.g. a custom rejection reason or comment).'},
        }
    tracker_tools = [
        {'name': 'my_applications',
         'description': "The user's application tracker: counts per status, share that got an answer, interviews and "
                        'offers, the skills missing in rejected vacancies, and the latest applications with their id, '
                        'title, company, status and rejection reason.',
         'parameters': {'type': 'object', 'properties': {}}},
    ] if tracker else []
    return [
        {'name': 'profession_overview',
         'description': 'Live profile of a profession: open vacancies, the skills they require with their share, '
                        "which of them the user has, and the user's skill fit.",
         'parameters': {'type': 'object', 'properties': {'profession': profession}, 'required': ['profession']}},
        {'name': 'find_vacancies',
         'description': f"Current vacancies of a profession open to candidates in {COUNTRY_NAMES[country]} that are closest to the user's "
                        'skills, with the required skills the user is missing. Optionally filter by city.',
         'parameters': {'type': 'object',
                        'properties': {
                            'profession': profession,
                            'city': {'type': 'string', 'description': f'Optional city in {COUNTRY_NAMES[country]}, e.g. ' + ('"moscow", "kazan".' if country == 'RU' else '"astana", "almaty".')},
                        },
                        'required': ['profession']}},
        {'name': 'skill_demand',
         'description': 'Which professions require a skill and in what share of their current vacancies.',
         'parameters': {'type': 'object', 'properties': {'skill': skill}, 'required': ['skill']}},
        {'name': 'find_courses',
         'description': 'Courses for a skill from the CareerFlow catalog, best first.',
         'parameters': {'type': 'object', 'properties': {'skill': skill}, 'required': ['skill']}},
        *tracker_tools,
        {'name': 'propose_action',
         'description': 'Suggest an action on the page; the user confirms it with a button. ' + action_help,
         'parameters': {'type': 'object', 'properties': parameters, 'required': ['action']}},
    ]


class Tracker:
    """The signed-in user's application tracker, read when a tool needs it."""

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id

    def applications(self) -> list[dict]:
        from infrastructure import application_store
        return application_store.list_job_applications(self.user_id)

    def profile_skills(self) -> list[str]:
        from infrastructure import account_store
        return account_store.latest_profile_skills(self.user_id)

    def vacancy(self, source: str, source_id: str) -> dict | None:
        from infrastructure import market_store
        return market_store.get_vacancy(source, source_id)


class AssistantTools:
    def __init__(self, result: dict, profiles: dict[str, ProfessionProfile] | None, course_finder: Any, lang: str,
                 list_vacancies: Callable[[str], list[dict]] | None = None, tracker: Tracker | None = None) -> None:
        self.result = result
        self.profiles = profiles or {}
        self.course_finder = course_finder
        self.lang = lang
        self.known = canonical_skills(result_skills(result))
        self.country = result_country(result)
        self._list_vacancies = list_vacancies or (lambda profession: _recent_vacancies(profession, self.country))
        self.tracker = tracker
        self.actions: list[dict] = []  # proposed since the last take_actions()
        self.proposed: list[dict] = []  # every proposal of this answer

    @property
    def professions(self) -> list[str]:
        return sorted(self.profiles or self.result.get('final_scores') or {})

    def declarations(self) -> list[dict[str, Any]]:
        return declarations(self.professions, tracker=self.tracker is not None, country=self.country)

    def run(self, name: str, arguments: dict | None) -> str:
        """Run one tool call and return its JSON result. Errors become results the model can read."""
        arguments = arguments if isinstance(arguments, dict) else {}
        handler = {'profession_overview': self.profession_overview, 'find_vacancies': self.find_vacancies,
                   'skill_demand': self.skill_demand, 'find_courses': self.find_courses,
                   'my_applications': self.my_applications, 'propose_action': self.propose_action}.get(name)
        if handler is None or (name == 'my_applications' and self.tracker is None):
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

    def find_vacancies(self, profession: str = '', city: str = '') -> dict:
        if profession not in self.professions:
            return {'error': 'unknown profession', 'professions': self.professions}
        rows = self._list_vacancies(profession)
        target_city = (normalize_city(city, self.country) or str(city).strip().lower()) if str(city or '').strip() else None
        if target_city:
            rows = [
                row for row in rows
                if (normalize_city(row.get('location_city'), self.country) or str(row.get('location_city') or '').strip().lower()) == target_city
            ]
        data = match_vacancies(rows, self.known, self.country)
        jobs = [job for job in data['ready'] + data['almost'] if job['matched_skills'] and shareable(job)][:MAX_JOBS]
        response: dict[str, Any] = {
            'profession': profession,
            'open_vacancies': data['total'],
            'closest': [{'title': _clip(job.get('title')), 'company': _clip(job.get('company')), 'url': job.get('url'),
                         'source': job.get('source'), 'source_id': job.get('source_id'),
                         'city': job.get('location_city'), 'work_format': effective_work_format(job),
                         'seniority': job.get('seniority'), 'missing_skills': job['missing_skills'],
                         'nice_to_have': job.get('nice_skills') or []} for job in jobs],
        }
        if target_city:
            response['city'] = target_city
        return response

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

    def my_applications(self) -> dict:
        assert self.tracker is not None
        items = self.tracker.applications()
        data = job_applications.summary(items, self.tracker.profile_skills())
        return {'summary': {key: data[key] for key in ('total', 'by_status', 'reached', 'answer_rate', 'missing_in_rejections')},
                'applications': [{'id': item['id'], 'title': _clip(item.get('title')), 'company': _clip(item.get('company')),
                                  'status': item['status'], 'reason': item.get('reason'),
                                  'applied': str(item.get('applied_at') or '')[:10]} for item in items[:MAX_APPLICATIONS_SHOWN]],
                'not_shown': max(0, len(items) - MAX_APPLICATIONS_SHOWN)}

    def propose_action(self, action: str = '', profession: str = '', skills: list | None = None, **fields: Any) -> dict:
        allowed = ACTIONS + (TRACKER_ACTIONS if self.tracker else ())
        if action not in allowed:
            return {'error': 'unknown action', 'actions': list(allowed)}
        if action in TRACKER_ACTIONS:
            proposal = self._tracker_proposal(action, fields)  # a proposal has 'action'; anything else is the reply
            return self._record(proposal) if 'action' in proposal else proposal
        proposal: dict[str, Any] = {'action': action}
        if profession:
            if profession not in self.professions:
                return {'error': 'unknown profession', 'professions': self.professions}
            proposal['profession'] = profession
        elif action == 'open_profession':
            return {'error': 'open_profession needs a profession'}
        if action in SKILL_ACTIONS:
            names = list(dict.fromkeys(_skill(item) for item in skills or [] if isinstance(item, str) and item.strip()))
            if action == 'add_skills':
                names = [name for name in names if name not in self.known]
                if skills and not names:
                    return {'error': 'the user already has these skills'}
            if not names:
                return {'error': f'{action} needs skills'}
            proposal['skills'] = names[:MAX_ACTION_SKILLS]
        if action == 'set_course_filters':
            filters = {key: str(fields[key]).strip().lower() for key in COURSE_FILTERS if fields.get(key)}
            wrong = {key: list(COURSE_FILTERS[key]) for key, value in filters.items() if value not in COURSE_FILTERS[key]}
            if wrong:
                return {'error': 'unknown filter value', 'allowed': wrong}
            if not filters:
                return {'error': 'set_course_filters needs price, language or certificate'}
            proposal['filters'] = filters
        return self._record(proposal)

    def _tracker_proposal(self, action: str, fields: dict) -> dict:
        assert self.tracker is not None
        if action == 'track_application':
            source, source_id = str(fields.get('source') or '').strip(), str(fields.get('source_id') or '').strip()
            if not (source and source_id):
                return {'error': 'track_application needs source and source_id from find_vacancies'}
            vacancy = self.tracker.vacancy(source, source_id)
            if not vacancy:
                return {'error': 'no such vacancy; use source and source_id exactly as find_vacancies returned them'}
            if any(item.get('source') == source and item.get('source_id') == source_id for item in self.tracker.applications()):
                return {'status': 'already in the tracker; nothing to do'}
            return {'action': action, 'source': source, 'source_id': source_id,
                    'title': _clip(vacancy.get('title')), 'company': _clip(vacancy.get('company')) or None}
        item = next((item for item in self.tracker.applications() if item['id'] == str(fields.get('application_id') or '')), None)
        if item is None:
            return {'error': 'no such application; take its id from my_applications'}
        status = str(fields.get('status') or '').strip().lower() or None
        reason = str(fields.get('reason') or '').strip().lower() or None
        note = ' '.join(str(fields.get('note') or '').split())[:MAX_NOTE] or None
        if status and status not in job_applications.STATUSES:
            return {'error': 'unknown status', 'statuses': list(job_applications.STATUSES)}
        if reason and reason not in job_applications.REASONS:
            return {'error': 'unknown reason', 'reasons': list(job_applications.REASONS)}
        if reason and (status or item['status']) != 'rejected':
            return {'error': 'a reason is only for a rejection'}
        if not status and not reason and not note:
            return {'error': 'update_application needs a status, reason, or note'}
        proposal = {'action': action, 'application_id': item['id'], 'title': _clip(item.get('title')),
                    'company': _clip(item.get('company')) or None}
        if status:
            proposal['status'] = status
        if reason:
            proposal['reason'] = reason
        if note:
            proposal['note'] = note
        return proposal

    def _record(self, proposal: dict) -> dict:
        if proposal in self.proposed:
            return {'status': 'already proposed'}
        self.proposed.append(proposal)
        self.actions.append(proposal)
        return {'status': 'not done yet: a button under your answer lets the user do it',
                'note': 'Do not write that it is done; tell the user to press the button below.'}


_PARAMETERS = {'profession_overview': {'profession'}, 'find_vacancies': {'profession', 'city'}, 'skill_demand': {'skill'},
               'find_courses': {'skill'}, 'my_applications': set(),
               'propose_action': {'action', 'profession', 'skills', 'price', 'language', 'certificate', 'source',
                                  'source_id', 'application_id', 'status', 'reason', 'note'}}


def _recent_vacancies(profession: str, country: str) -> list[dict]:
    from infrastructure import database, market_store
    return market_store.list_recent_vacancies(profession, country, database.now() - timedelta(days=WINDOW_DAYS))


def _skill(value: Any) -> str:
    text = str(value or '').strip().lower()[:60]
    canonical = canonical_skills([text])
    return min(canonical) if len(canonical) == 1 else text


def _clip(value: Any) -> str:
    return ' '.join(str(value or '').split())[:MAX_FIELD]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
