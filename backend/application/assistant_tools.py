"""Tools the career assistant can call while answering.

Read tools run on the server and return live data as JSON: the professions by open vacancies, profession profiles
and skill demand from the vacancies of the last 30 days, the closest vacancies to the user's skills, salaries, vacancies by
city, courses for a skill, and, for a signed-in user, their application tracker (titles, companies, statuses and rejection reasons; never their notes).

The assistant never changes anything itself. `propose_action` only records a suggestion; the page shows
it as a card, and the action runs when the user presses its button. The model is told the same, so it
does not claim an action is done. Every proposal is checked here first: a vacancy must exist, an application
must be the user's, a status, reason or course filter must be one the page knows. Vacancy text is written by
third parties and could ask the model for anything, which is one more reason nothing runs without the user.

Vacancy titles and company names are third-party text, so they are clipped and passed as data.
"""
import json
from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from application import job_applications
from application.assistant_context import COUNTRY, WINDOW_DAYS, result_country, result_skills
from application.market_profiles import MIN_JOBS, ProfessionProfile, fit
from application.mcp_arguments import format_salary
from application.profession_names import PROFESSIONS
from application.profession_pages import MIN_SAMPLE, salary_summary
from application.vacancy_matches import (
    ALMOST_MAX_MISSING, MIN_JOB_SKILLS, canonical_skills, known_skills, match_vacancies,
)
from domain.languages import LANGUAGES
from domain.postings import (
    COUNTRY_NAMES, WORK_FORMATS, effective_work_format, every_city, in_city, matches_level, normalize_city, shareable,
)
from core.logging import log_failure

MAX_JOBS = 5
MAX_FURTHER_JOBS = 3
MAX_CITIES = 8
MAX_PROFESSIONS_IN_CITY = 10
LEVELS = ('junior', 'middle', 'senior', 'lead')
# What someone who asks for work "as a programmer" may mean; the rest of IT (QA, support, analysts) is not that.
DEVELOPERS = ('Software Engineer', 'Backend Developer', 'Frontend Developer', 'Full-stack Developer', 'Mobile Developer',
              '1C Developer')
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
that is not in the context (another profession, a skill's demand, salaries, a city, concrete vacancies or courses).
Do not call a tool for something the context already answers.
Of a single city the context only counts the vacancies of one profession. For its openings, levels, pay, work formats or another
profession call find_vacancies or vacancies_by_city with the city before you answer. Never write that a search is needed or possible: make it yourself.
Never answer a question about demand, vacancies, salaries, cities or a skill's usefulness from general knowledge: take the
figures from the context or call the tool first, even when you are sure of the answer. You can call several tools at once.
- which profession has the most vacancies: market_overview
- is a skill worth learning or in demand, or does anyone need it: skill_demand (once per skill)
- pay: salary_stats (once per profession when comparing)
- where the jobs are, or what a city has: vacancies_by_city
- remote, hybrid or office: vacancies_by_work_format in find_vacancies and vacancies_by_city
- concrete openings: find_vacancies, with city and level only when the user names them; when the user names no profession,
  check the city with vacancies_by_city or ask which one they mean
- "a programmer" or "a developer" without a direction is not one profession: leave the profession out of vacancies_by_city and
  use its developers part, never the total of all IT professions
Say what a figure covers: the profession, the city or whole country, and the level. A figure for the country is not one for a
city, and a figure for all levels is not one for juniors. Answer every part of the question; for a part the data does not
cover, say that CareerFlow has no such data. Say nothing about the level, city, pay or work format of vacancies unless the data
states it: a total is not a number of remote vacancies, and the formats of the whole country are not those of a city.
When a result has tell_the_user, your answer must include what it says.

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
You cannot apply to vacancies, send a resume or write to employers for the user, and signing in does not change that. When
asked to, say so plainly: the user applies on the vacancy's own page. The application tracker only keeps a record of where the
user has applied, so do not offer it as a way to apply.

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


def declarations(professions: list[str], tracker: bool = False, country: str = COUNTRY, thin: list[str] | None = None) -> list[dict[str, Any]]:
    """Tool definitions in a provider-neutral shape: name, description, JSON schema of the arguments. The tracker
    tool and actions are declared only for a signed-in user. `thin` are professions with too few vacancies for a profile."""
    profession = {'type': 'string', 'enum': professions} if professions else {'type': 'string'}
    # Developers of one language are counted inside the wider professions and have vacancies and pay, but no profile.
    counted = {'type': 'string', 'enum': [*professions, *(thin or [])]} if professions else {'type': 'string'}
    market = {'type': 'string', 'enum': [*counted['enum'], *LANGUAGES]} if professions else {'type': 'string'}
    level = {'type': 'string', 'enum': list(LEVELS), 'description': 'Optional, when the user names a level.'}
    # No example city here: the model took one from the description when the user had named none.
    city = {'type': 'string', 'description': f'Only when the user names a city in {COUNTRY_NAMES[country]}: its plain English name. '
            'Leave it out for the whole country and for remote work.'}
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
        {'name': 'market_overview',
         'description': 'Every profession with its number of open vacancies, the most in demand first.',
         'parameters': {'type': 'object', 'properties': {}}},
        {'name': 'profession_overview',
         'description': 'Live profile of a profession: open vacancies, the skills they require with their share, '
                        "which of them the user has, and the user's skill fit.",
         'parameters': {'type': 'object', 'properties': {'profession': counted}, 'required': ['profession']}},
        {'name': 'find_vacancies',
         'description': f"Current vacancies of a profession open to candidates in {COUNTRY_NAMES[country]} that are closest to the user's "
                        'skills, with the required skills the user is missing and the salary when stated. Also how many '
                        'vacancies each level and each work format (office, hybrid, remote) has.',
         'parameters': {'type': 'object', 'properties': {'profession': market, 'city': city, 'level': level},
                        'required': ['profession']}},
        {'name': 'salary_stats',
         'description': 'Monthly pay of a profession: median and quartiles per currency, from the vacancies that state it.',
         'parameters': {'type': 'object', 'properties': {'profession': market, 'city': city, 'level': level},
                        'required': ['profession']}},
        {'name': 'vacancies_by_city',
         'description': 'Without a city: the cities with the most vacancies, of one profession (with pay) or of all. With a '
                        'city: how many vacancies it has in each profession, and for developers of all kinds together. Both '
                        'count the work formats (office, hybrid, remote) of each city.',
         'parameters': {'type': 'object', 'properties': {'profession': market, 'city': city, 'level': level}}},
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
                 list_vacancies: Callable[[str | None], list[dict]] | None = None, tracker: Tracker | None = None) -> None:
        self.result = result
        self.profiles = profiles or {}
        self.course_finder = course_finder
        self.lang = lang
        self.known = known_skills(result_skills(result))
        self.country = result_country(result)
        self._list_vacancies = list_vacancies or (lambda profession: _recent_vacancies(profession, self.country))
        self.tracker = tracker
        self.actions: list[dict] = []  # proposed since the last take_actions()
        self.proposed: list[dict] = []  # every proposal of this answer

    @property
    def professions(self) -> list[str]:
        return sorted(self.profiles or self.result.get('final_scores') or {})

    @property
    def thin(self) -> list[str]:
        """Professions with too few vacancies for skill shares; their openings and pay can still be told. None without live
        profiles: then nothing is known about how many vacancies a profession has."""
        return [name for name in PROFESSIONS if name not in self.profiles] if self.profiles else []

    def declarations(self) -> list[dict[str, Any]]:
        return declarations(self.professions, tracker=self.tracker is not None, country=self.country, thin=self.thin)

    def run(self, name: str, arguments: dict | None) -> str:
        """Run one tool call and return its JSON result. Errors become results the model can read."""
        arguments = arguments if isinstance(arguments, dict) else {}
        handler = {'market_overview': self.market_overview, 'salary_stats': self.salary_stats,
                   'vacancies_by_city': self.vacancies_by_city,
                   'profession_overview': self.profession_overview, 'find_vacancies': self.find_vacancies,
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

    def market_overview(self) -> dict:
        if not self.profiles:
            return {'error': 'no live data'}
        return {'country': COUNTRY_NAMES[self.country], 'days': WINDOW_DAYS, 'professions': [
            {'profession': profile.name, 'open_vacancies': profile.jobs}
            for profile in sorted(self.profiles.values(), key=lambda profile: (-profile.jobs, profile.name))],
            'too_few_vacancies_for_skill_shares': self.thin}

    def _segment(self, profession: str, city: str, level: str) -> tuple[list[dict], dict[str, Any], dict | None]:
        """The open postings of a profession (every one for '') in a city, what they cover, and an error for the model.
        They are not filtered by level yet: its count and the postings that state none matter too."""
        if profession and profession not in (*self.professions, *self.thin, *LANGUAGES):
            return [], {}, {'error': 'unknown profession', 'professions': [*self.professions, *self.thin]}
        if level and level not in LEVELS:
            return [], {}, {'error': 'unknown level', 'levels': list(LEVELS)}
        rows = country_rows = self._list_vacancies(profession or None)
        covers: dict[str, Any] = {'profession': profession or 'all'}
        if str(city or '').strip().lower() == COUNTRY_NAMES[self.country].lower():
            city = ''
        if str(city or '').strip():
            name = normalize_city(city, self.country) or str(city).strip().lower()
            rows = in_city(rows, name)
            if not rows and not normalize_city(city, self.country):
                return [], {}, {'error': f'city "{_clip(city)}" is not recognized; use its plain English name, e.g. "astana". '
                                         'This does not mean it has no vacancies.'}
            covers['city'] = name
            if not rows:  # a bare zero was told as "there is no data"
                elsewhere = [row for row in country_rows if not level or matches_level(row, level)]
                covers['whole_country'] = {'open_vacancies': len(elsewhere), 'vacancies_by_work_format': _work_formats(elsewhere)}
        else:
            covers['country'] = COUNTRY_NAMES[self.country]
        if level:
            covers['level'] = level
        return rows, covers, None

    def salary_stats(self, profession: str = '', city: str = '', level: str = '') -> dict:
        if not profession:
            return {'error': 'salary_stats needs a profession', 'professions': self.professions}
        rows, covers, error = self._segment(profession, city, level)
        if error:
            return error
        data = salary_summary([row for row in rows if not level or matches_level(row, level)])
        response = covers | {'open_vacancies': data['open'], 'vacancies_with_salary': data['with_salary'],
                             'monthly_pay': data['groups']}
        if not data['groups']:
            response['note'] = (f'Too little data: under {MIN_SAMPLE} vacancies state pay in one currency. Say so, give no figure; '
                                'a wider search (without city or level) may have one, but say what it covers.')
        return response

    def vacancies_by_city(self, profession: str = '', city: str = '', level: str = '') -> dict:
        rows, covers, error = self._segment(profession, city, level)
        if error:
            return error
        if 'city' in covers:
            rows = [row for row in rows if not level or matches_level(row, level)]
            counts = Counter(row.get('profession') for row in rows)
            response = covers | {'open_vacancies': len(rows), 'by_profession': [
                {'profession': name, 'open_vacancies': count} for name, count in counts.most_common(MAX_PROFESSIONS_IN_CITY)],
                'vacancies_by_work_format': _work_formats(rows)}
            if not profession:
                developers = {name: counts[name] for name in DEVELOPERS if counts[name]}
                response['developers'] = {'open_vacancies': sum(developers.values()), 'by_profession': developers}
                response['note'] = ('open_vacancies counts every IT profession, also QA, support and analysts. For programmers use '
                                    'developers.')
            return response
        cities: dict[str, list[dict]] = {}
        elsewhere = 0  # remote jobs, and jobs of other countries open to people here
        for row in rows:
            for posting in every_city(row):
                if level and not matches_level(posting, level):
                    continue
                # Some sources name the city and no country; a city of this country is enough, as in_city has it.
                city_here = normalize_city(posting.get('location_city'), self.country)
                if city_here and posting.get('location_country') in (self.country, None):
                    cities.setdefault(posting['location_city'], []).append(posting)
                else:
                    elsewhere += 1
        largest = sorted(cities.items(), key=lambda item: (-len(item[1]), item[0]))[:MAX_CITIES]
        # Pay of all professions together would describe none of them.
        return covers | {'cities': [{'city': name, 'open_vacancies': len(found), 'vacancies_by_work_format': _work_formats(found)}
                                    | ({'monthly_pay': salary_summary(found)['groups']} if profession else {})
                                    for name, found in largest],
                         'remote_abroad_or_no_city': elsewhere}

    def profession_overview(self, profession: str = '') -> dict:
        profile = self.profiles.get(profession)
        if not profile and profession in self.thin:
            return {'profession': profession, 'note': f'Too few vacancies (under {MIN_JOBS}) for reliable skill shares: say so. '
                                                      'find_vacancies has its openings and salary_stats its pay.'}
        if not profile:
            return {'error': 'unknown profession or no live data', 'professions': self.professions}
        return {'profession': profession, 'open_vacancies_30_days': profile.jobs,
                'skill_fit_percent': _percent(fit(profile, self.known)),
                'required_skills': [{'skill': skill, 'percent_of_vacancies': _percent(share), 'user_has': skill in self.known}
                                    for skill, share in profile.shares.items()]}

    def find_vacancies(self, profession: str = '', city: str = '', level: str = '') -> dict:
        if not profession:
            return {'error': 'unknown profession', 'professions': self.professions}
        rows, covers, error = self._segment(profession, city, level)
        if error:
            return error
        by_level = Counter(_level(row) for row in rows)
        wanted = [row for row in rows if not level or matches_level(row, level)]
        data = match_vacancies(wanted, self.known, self.country)
        close = [job for job in data['ready'] + data['almost'] if job['matched_skills']]
        jobs = [job for job in close if shareable(job)][:MAX_JOBS]
        response = covers | {'open_vacancies': data['total'],
                             'vacancies_by_level': {name: by_level[name] for name in (*LEVELS, 'not stated') if by_level[name]},
                             'vacancies_by_work_format': _work_formats(wanted),
                             'closest': [_job(job, job['missing_skills'], job.get('nice_skills') or []) for job in jobs]}
        if len(jobs) < MAX_FURTHER_JOBS and (further := self._further(wanted)):
            response['further_from_the_user_skills'] = further
        tell = []
        if level and by_level['not stated']:
            tell.append(f'{by_level["not stated"]} more vacancies do not state a level: the user should check those themselves.')
        if on_site := sum(not shareable(job) for job in close):
            tell.append(f'{on_site} vacancies close to their skills cannot be shown in this chat; the user can open them on '
                        'CareerFlow\'s vacancies page.')
        if tell:
            response['tell_the_user'] = tell
        return response

    def _further(self, rows: list[dict]) -> list[dict]:
        """Vacancies that share a skill with the user but miss more of them than `closest` allows, the nearest first."""
        found = []
        for row in rows:
            skills = list(dict.fromkeys(row.get('skills') or []))
            missing = [skill for skill in skills if skill not in self.known]
            if shareable(row) and len(skills) >= MIN_JOB_SKILLS and ALMOST_MAX_MISSING < len(missing) < len(skills):
                found.append((row, missing))
        found.sort(key=lambda item: len(item[1]))
        return [_job(row, missing, []) for row, missing in found[:MAX_FURTHER_JOBS]]

    def skill_demand(self, skill: str = '') -> dict:
        name = _skill(skill)
        rows = [{'profession': profile.name, 'percent_of_vacancies': _percent(profile.shares[name]), 'vacancies': profile.jobs}
                for profile in self.profiles.values() if name in profile.shares]
        minor = sorted(profile.name for profile in self.profiles.values() if name in profile.related and name not in profile.shares)
        return {'skill': name, 'user_has': name in self.known,
                'required_by': sorted(rows, key=lambda row: -row['percent_of_vacancies']),
                'also_asked_in_a_few_vacancies_of': minor}

    def find_courses(self, skill: str = '') -> dict:
        name = _skill(skill)
        courses = self.course_finder.find_courses(name, self.lang)[:MAX_COURSES] if self.course_finder else []
        return {'skill': name, 'courses': [{key: course.get(key) for key in ('title', 'platform', 'course_url', 'rating', 'level', 'price_type', 'access', 'hours', 'language')}
                                           for course in courses]}

    def my_applications(self) -> dict:
        assert self.tracker is not None
        items = self.tracker.applications()
        data = job_applications.summary(items, self.tracker.profile_skills())
        rate = data['answer_rate']
        return {'summary': {key: data[key] for key in ('total', 'by_status', 'reached', 'missing_in_rejections')}
                | {'answer_rate_percent': None if rate is None else _percent(rate)},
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


_PARAMETERS = {'market_overview': set(), 'salary_stats': {'profession', 'city', 'level'},
               'vacancies_by_city': {'profession', 'city', 'level'},
               'profession_overview': {'profession'}, 'find_vacancies': {'profession', 'city', 'level'}, 'skill_demand': {'skill'},
               'find_courses': {'skill'}, 'my_applications': set(),
               'propose_action': {'action', 'profession', 'skills', 'price', 'language', 'certificate', 'source',
                                  'source_id', 'application_id', 'status', 'reason', 'note'}}


def _level(row: dict) -> str:
    return next((level for level in ('junior', 'lead', 'senior', 'middle') if matches_level(row, level)), 'not stated')


def _work_formats(rows: list[dict]) -> dict[str, int]:
    counts = Counter(effective_work_format(row) or 'not stated' for row in rows)
    return {name: counts[name] for name in (*WORK_FORMATS, 'not stated') if counts[name]}


def _job(job: dict, missing: list[str], nice: list[str]) -> dict[str, Any]:
    return {'title': _clip(job.get('title')), 'company': _clip(job.get('company')), 'url': job.get('url'),
            'source': job.get('source'), 'source_id': job.get('source_id'),
            'city': job.get('location_city'), 'work_format': effective_work_format(job),
            'seniority': job.get('seniority'), 'salary': format_salary(job),
            'missing_skills': missing, 'nice_to_have': nice} | (
                {'other_cities': job['other_cities']} if job.get('other_cities') else {})


def _recent_vacancies(profession: str | None, country: str) -> list[dict]:
    from infrastructure import database, market_store
    return market_store.list_recent_vacancies(profession, country, database.now() - timedelta(days=WINDOW_DAYS))


def _percent(share: float) -> int:
    """Whole percent: given 0.617, the model once told the user "617 percent"."""
    return round(share * 100)


def _skill(value: Any) -> str:
    text = str(value or '').strip().lower()[:60]
    canonical = canonical_skills([text])
    return min(canonical) if len(canonical) == 1 else text


def _clip(value: Any) -> str:
    return ' '.join(str(value or '').split())[:MAX_FIELD]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
