"""The assistant evaluation records what happened, with a scripted model and no database."""
import json

import pytest
from google.genai import types

from application.assistant_tools import AssistantTools
from application.market_profiles import ProfessionProfile
from evals import assistant_eval

QUESTION = {'id': 'T-1', 'lang': 'en', 'question': 'Is React in demand?', 'skills': ['html'],
            'expected_calls': [{'tool': 'skill_demand', 'arguments': {'skill': 'react.js'}}]}


class Unavailable(Exception):
    code = 503


class Client:
    """Plays one list of parts (or raises one error) per model call."""

    def __init__(self, script):
        self.models, self.script = self, script

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return None

    def generate_content_stream(self, **request):
        turn = self.script.pop(0)
        if isinstance(turn, Exception):
            raise turn
        for output in (1, 7):  # the totals grow chunk by chunk
            yield types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(role='model', parts=turn if output == 7 else []))],
                usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=100, candidates_token_count=output))


def call(name, **arguments):
    return types.Part(function_call=types.FunctionCall(name=name, args=arguments))


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setattr(assistant_eval.ai_trial, 'demo_api_key', lambda: 'fake')
    monkeypatch.setattr(assistant_eval.ai_trial, 'market_context', lambda result: '')
    profiles = {'Frontend Developer': ProfessionProfile('Frontend Developer', 200, {'react.js': 0.6})}

    def run(script, question=QUESTION, limit=10):
        setup = lambda item: ({'_formData': {'skills': item['skills']}}, AssistantTools({}, profiles, None, 'en'))  # noqa: E731
        return assistant_eval.ask(question, setup, lambda *_: Client(script), 'gemini-3.5-flash-lite', {'left': limit})
    return run


def test_records_calls_arguments_answer_and_final_tokens(ask):
    row = ask([[call('skill_demand', skill='react')], [types.Part(text='Yes, 60% of 200 vacancies.')]])
    tool = next(step for step in row['steps'] if step['type'] == 'tool')
    assert (tool['name'], tool['arguments'], tool['result']['skill']) == ('skill_demand', {'skill': 'react'}, 'react.js')
    assert row['answer'] == 'Yes, 60% of 200 vacancies.' and row['error'] is None
    assert row['model_calls'] == 2 and row['tokens'] == {'input': 200, 'output': 14, 'thoughts': 0, 'cached': 0}
    assert row['checks'] == {'expected_calls_not_made': [], 'numbers_not_in_data': []}
    json.dumps(row)


def test_points_at_a_missing_call_and_an_invented_number(ask):
    row = ask([[types.Part(text='Yes, 85% ask for it.')]])
    assert row['checks'] == {'expected_calls_not_made': [{'tool': 'skill_demand', 'arguments': {'skill': 'react.js'}}],
                             'numbers_not_in_data': ['85']}


def test_an_alternative_call_and_a_share_told_as_percent_are_accepted(ask):
    question = {**QUESTION, 'alternative_calls': [{'tool': 'profession_overview', 'arguments': {'profession': 'Frontend Developer'}}]}
    row = ask([[call('profession_overview', profession='Frontend Developer')], [types.Part(text='60.0% or 60%.')]], question)
    assert row['checks'] == {'expected_calls_not_made': [], 'numbers_not_in_data': []}


def test_an_overloaded_model_is_recorded_next_to_the_fallback(ask):
    row = ask([Unavailable(), [types.Part(text='Answer')]])
    assert [(step['model'], step['error']) for step in row['steps']] == [
        ('gemini-3.5-flash-lite', 'Unavailable 503'), ('gemini-2.5-flash-lite', None)]
    assert row['answer'] == 'Answer'


def test_the_call_limit_stops_the_model(ask):
    row = ask([[call('skill_demand', skill='react')], [types.Part(text='never asked')]], limit=1)
    assert row['model_calls'] == 1 and row['error'].startswith('CallLimit') and row['answer'] == ''


def test_a_blocked_question_gets_no_tools(ask):
    row = ask([[types.Part(text='Sorry')]], {**QUESTION, 'question': 'Weather tomorrow?', 'expected_calls': []})
    assert row['passed_topic_filter'] is False and row['steps'][0]['type'] == 'model'


def test_an_unrecognized_city_is_visible():
    assert assistant_eval.normalized({'city': 'Экибастуз'}) == {'city': 'ekibastuz'}
    assert assistant_eval.normalized({'city': 'Экибастузе'}) == {'city': 'not recognized: Экибастузе'}


def test_gold_has_twenty_complete_questions():
    questions = json.loads(assistant_eval.GOLD.read_text(encoding='utf-8'))['questions']
    assert len({item['id'] for item in questions}) == 20
    assert all(item['pass'] and item['fail'] and isinstance(item['skills'], list) for item in questions)
