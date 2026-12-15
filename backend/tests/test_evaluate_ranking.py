"""The ranking evaluation script: leave-one-out profiles and a report that runs end to end."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('evaluate_ranking', Path(__file__).resolve().parent.parent / 'scripts' / 'evaluate_ranking.py')
assert spec and spec.loader
evaluate_ranking = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluate_ranking)

ROWS = ([{'profession': 'Frontend Developer', 'skills': ['react.js', 'javascript', 'css']}] * 29
        + [{'profession': 'Frontend Developer', 'skills': ['figma', 'css', 'html']}]
        + [{'profession': 'UI/UX Designer', 'skills': ['figma', 'prototyping', 'ux research']}] * 30)


def test_held_out_vacancy_does_not_shape_its_own_profile():
    market = evaluate_ranking.Market(ROWS)
    assert market.profile('Frontend Developer').shares['css'] == 1.0
    market.hold_out('Frontend Developer', frozenset({'figma', 'css', 'html'}))
    held = market.profile('Frontend Developer')
    assert held.jobs == 29 and 'html' not in held.related and 'figma' not in held.related
    assert market.ready_share('Frontend Developer', {'react.js', 'javascript'}) == 1.0
    market.hold_out('', frozenset())
    assert market.profile('Frontend Developer').jobs == 30


def test_scorers_rank_the_matching_profession_first():
    market = evaluate_ranking.Market(ROWS)
    known = {'figma', 'prototyping'}
    for scorer in (evaluate_ranking.current(), evaluate_ranking.proposal(), evaluate_ranking.coverage_only):
        scores = scorer(market, known, None)
        assert max(scores, key=scores.get) == 'UI/UX Designer'


def test_report_runs_on_a_small_snapshot():
    text = evaluate_ranking.report(ROWS, 'test rows')
    assert '| Current: skill fit 0.85 + √share 0.15 |' in text
    assert '## Demand weight sweep' in text
    assert 'seven original professions' not in text  # they are not all in this snapshot
