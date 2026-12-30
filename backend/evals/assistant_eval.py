"""Runs the site assistant on the questions of assistant_gold.json and saves what it did.

The answer goes through the same code as POST /ai/preview: topic filter, context, tools, step limit and fallback
models. Only the Gemini client is wrapped, to record every model response, and nothing is written to the database.
Grades (pass, partial, fail) are given by a person; `checks` only points at what to look at.

    python evals/assistant_eval.py --fake                          # free: a scripted model, live market data
    python evals/assistant_eval.py --ids CF-001,CF-024 --max-model-calls 6 --paid
"""
import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

from application import ai_trial  # noqa: E402
from application.assistant_tools import AssistantTools, _skill  # noqa: E402
from application.runtime import Runtime  # noqa: E402
from domain.chat_policy import is_career_chat_allowed  # noqa: E402
from domain.postings import normalize_city  # noqa: E402

GOLD = BACKEND / 'evals' / 'assistant_gold.json'
RESULTS = BACKEND / 'evals' / 'results'


class CallLimit(RuntimeError):
    """The agreed number of model calls is used up."""


class Recorder:
    """Everything that happened while one question was answered, in order."""

    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []
        self.prompt = ''

    def tool_calls(self) -> list[dict[str, Any]]:
        return [step for step in self.steps if step['type'] == 'tool']


class RecordingModels:
    def __init__(self, models: Any, recorder: Recorder, budget: dict[str, int]) -> None:
        self.models, self.recorder, self.budget = models, recorder, budget

    def generate_content_stream(self, *, model: str, contents: list, config: Any):
        if self.budget['left'] <= 0:
            raise CallLimit('model call limit reached')
        self.budget['left'] -= 1
        if not self.recorder.prompt:
            self.recorder.prompt = contents[-1].parts[0].text
        step: dict[str, Any] = {'type': 'model', 'model': model, 'seconds': 0.0, 'tokens': None, 'error': None}
        self.recorder.steps.append(step)
        started = time.perf_counter()
        try:
            for chunk in self.models.generate_content_stream(model=model, contents=contents, config=config):
                usage = chunk.usage_metadata
                if usage:  # each chunk repeats the totals so far; the last one has the final numbers
                    step['tokens'] = {'input': usage.prompt_token_count or 0, 'output': usage.candidates_token_count or 0,
                                      'thoughts': usage.thoughts_token_count or 0, 'cached': usage.cached_content_token_count or 0}
                yield chunk
        except Exception as error:
            step['error'] = f'{type(error).__name__} {getattr(error, "code", "")}'.strip()
            raise
        finally:
            step['seconds'] = round(time.perf_counter() - started, 2)


class RecordingClient:
    """Stands in for genai.Client; `client` is the real one or a fake."""

    def __init__(self, client: Any, recorder: Recorder, budget: dict[str, int]) -> None:
        self.client = client
        self.models = RecordingModels(client.models, recorder, budget)

    def __enter__(self):
        self.client.__enter__()
        return self

    def __exit__(self, *details: Any) -> None:
        self.client.__exit__(*details)


class RecordingTools:
    def __init__(self, tools: AssistantTools, recorder: Recorder) -> None:
        self.tools, self.recorder = tools, recorder

    def declarations(self) -> list[dict]:
        return self.tools.declarations()

    def take_actions(self) -> list[dict]:
        return self.tools.take_actions()

    def run(self, name: str, arguments: dict | None) -> str:
        started = time.perf_counter()
        result = self.tools.run(name, arguments)
        data = json.loads(result)
        self.recorder.steps.append({'type': 'tool', 'name': name, 'arguments': arguments, 'result': data,
                                    'error': data.get('error'), 'seconds': round(time.perf_counter() - started, 2)})
        return result


class EmptyTracker:
    """A signed-in user without applications, so no real user's data is read."""

    def __init__(self, skills: list[str]) -> None:
        self.skills = skills

    def applications(self) -> list[dict]:
        return []

    def profile_skills(self) -> list[str]:
        return self.skills

    def vacancy(self, source: str, source_id: str) -> dict | None:
        from infrastructure import market_store
        return market_store.get_vacancy(source, source_id)


class ReadOnlyRuntime(Runtime):
    def fill_courses_in_background(self, skills: list[str], lang: str, store: bool) -> None:
        return None  # the site would write the courses it finds to the database


def read_only_database() -> None:
    import sqlalchemy as sa

    from infrastructure import database

    @sa.event.listens_for(database.get_engine(), 'begin')
    def forbid_writes(connection: Any) -> None:
        connection.exec_driver_sql('SET TRANSACTION READ ONLY')


def live_setup(question: dict) -> tuple[dict, AssistantTools]:
    """The recommendation and the tools the site would build for this person."""
    from application.course_lookup import StoredCourses
    from application.recommendations import RecommendationService

    runtime = live_setup.runtime = getattr(live_setup, 'runtime', None) or ReadOnlyRuntime()
    result = RecommendationService(runtime).recommend({'skills': question['skills'], 'lang': question['lang'], 'country': 'KZ'})
    return result, AssistantTools(result, runtime.profiles().get(), StoredCourses(runtime), question['lang'],
                                  tracker=EmptyTracker(question['skills']))


def normalized(arguments: dict | None) -> dict:
    values = dict(arguments or {})
    if 'skill' in values:
        values['skill'] = _skill(values['skill'])
    if 'skills' in values:
        values['skills'] = sorted(_skill(skill) for skill in values['skills'] or [])
    for key in ('city', 'place'):
        if values.get(key):
            values[key] = normalize_city(str(values[key]), 'KZ') or f'not recognized: {values[key]}'
    return values


def _numbers(text: str) -> set[str]:
    joined = re.sub(r'(?<=\d)[\s\u00a0\u202f,](?=\d{3}(?!\d))', '', text)
    return {re.sub(r'\.0+$', '', number.replace(',', '.')) for number in re.findall(r'\d+(?:[.,]\d+)?', joined)}


def checks(question: dict, recorder: Recorder, answer: str) -> dict[str, Any]:
    """Hints for the person who grades. A missing call is not a failure when the context already had the data."""
    made = [(call['name'], normalized(call['arguments'])) for call in recorder.tool_calls()]

    def was_made(call: dict) -> bool:
        wanted = {key: value for key, value in normalized(call['arguments']).items() if '<' not in str(value)}
        return any(name == call['tool'] and wanted.items() <= arguments.items() for name, arguments in made)

    expected = [] if any(was_made(call) for call in question.get('alternative_calls', [])) else question['expected_calls']
    missing = [{'tool': call['tool'], 'arguments': call['arguments']} for call in expected
               if call.get('available') != 'after_change' and not was_made(call)]
    sources = ' '.join([question['question'], recorder.prompt,
                        *(json.dumps(call['result'], ensure_ascii=False) for call in recorder.tool_calls())])
    known = _numbers(sources)
    shares = [float(number) * 100 for number in known if number.startswith('0.')]
    known |= {text for share in shares for text in (f'{share:.0f}', f'{share:.1f}')}  # 0.375 is told as 38% or 37.5%
    return {'expected_calls_not_made': missing, 'numbers_not_in_data': sorted(_numbers(answer) - known)}


def ask(question: dict, setup: Any, make_client: Any, model: str, budget: dict[str, int]) -> dict[str, Any]:
    recorder = Recorder()
    result, tools = setup(question)
    allowed = is_career_chat_allowed(question['question'])
    original, answer, actions, error = genai.Client, '', [], None
    genai.Client = lambda **options: RecordingClient(make_client(question, original, options), recorder, budget)
    started = time.perf_counter()
    try:
        answer, actions = ai_trial.answer(result, [], question['question'], question['lang'], model,
                                          RecordingTools(tools, recorder) if allowed else None)
    except Exception as problem:
        # Only the type and the code: a provider's message can quote the request.
        error = f'{type(problem).__name__} {getattr(problem, "code", "")}'.strip()
    finally:
        genai.Client = original
    models = [step for step in recorder.steps if step['type'] == 'model']
    return {
        'id': question['id'], 'lang': question['lang'], 'question': question['question'], 'skills': question['skills'],
        'top_profession': result.get('top_profession'), 'passed_topic_filter': allowed,
        'answer': answer, 'actions': actions, 'error': error,
        'seconds': round(time.perf_counter() - started, 2), 'model_calls': len(models),
        'tokens': {kind: sum((step['tokens'] or {}).get(kind, 0) for step in models) for kind in ('input', 'output', 'thoughts', 'cached')},
        'steps': recorder.steps, 'prompt': recorder.prompt,
        'checks': checks(question, recorder, answer), 'grade': None, 'grade_reason': None,
    }


class FakeClient:
    """Makes the expected calls that exist today, then answers. Checks the script, not the assistant."""

    def __init__(self, question: dict) -> None:
        self.models = self
        self.calls = [call for call in question['expected_calls'] if call.get('available') != 'after_change'
                      and '<' not in json.dumps(call['arguments'])]

    def __enter__(self):
        return self

    def __exit__(self, *details: Any) -> None:
        return None

    def generate_content_stream(self, *, model: str, contents: list, config: Any):
        calls, self.calls = self.calls, []
        parts = [types.Part(function_call=types.FunctionCall(name=call['tool'], args=call['arguments'])) for call in calls]
        yield types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(role='model', parts=parts or [types.Part(text='Fake answer: 987654.')]))],
            usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=100, candidates_token_count=10))


def commit() -> str:
    def git(*command: str) -> str:
        return subprocess.run(['git', *command], cwd=BACKEND, capture_output=True, text=True).stdout.strip()
    return git('rev-parse', '--short', 'HEAD') + ('+changes' if git('status', '--porcelain', '--untracked-files=no') else '')


def main() -> None:
    from core.settings import PREVIEW_MODEL

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--fake', action='store_true', help='scripted model, no paid calls')
    mode.add_argument('--paid', action='store_true', help='real Gemini calls with the key from .env')
    parser.add_argument('--gold', type=Path, default=GOLD, help='questions file; the first 20 by default')
    parser.add_argument('--ids', help='comma-separated question ids; all by default')
    parser.add_argument('--max-model-calls', type=int, help='required with --paid: stop after this many model calls')
    args = parser.parse_args()
    if args.paid and not args.max_model_calls:
        parser.error('--paid needs --max-model-calls')
    sys.stdout.reconfigure(encoding='utf-8')
    questions = json.loads(args.gold.read_text(encoding='utf-8'))['questions']
    if args.ids:
        wanted = args.ids.split(',')
        if unknown := set(wanted) - {question['id'] for question in questions}:
            parser.error(f'unknown ids: {sorted(unknown)}')
        questions = [question for question in questions if question['id'] in wanted]
    read_only_database()
    if args.fake:
        ai_trial.demo_api_key = lambda: 'fake'
    budget = {'left': args.max_model_calls or 1000}
    make_client = (lambda question, client, options: FakeClient(question)) if args.fake else (lambda question, client, options: client(**options))
    now = datetime.now(timezone.utc)
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f'{now:%Y%m%d-%H%M%S}-{"fake" if args.fake else "paid"}.json'
    report = {'started': now.isoformat(), 'commit': commit(), 'mode': 'fake' if args.fake else 'paid', 'model': PREVIEW_MODEL, 'gold': args.gold.name, 'answers': []}
    for question in questions:
        row = ask(question, live_setup, make_client, PREVIEW_MODEL, budget)
        report['answers'].append(row)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')  # kept if a later one fails
        print(row['id'], f"{row['seconds']}s", f"model calls {row['model_calls']}", f"tokens {row['tokens']['input']}+{row['tokens']['output']}",
              'tools:', ', '.join(step['name'] for step in row['steps'] if step['type'] == 'tool') or '-', row['error'] or '')
        if budget['left'] <= 0:
            print('Model call limit reached.')
            break
    print(path)


if __name__ == '__main__':
    main()
