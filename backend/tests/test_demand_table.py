"""The precomputed weekly demand table that the server reads instead of training LightGBM."""
import json
from datetime import date, timedelta

import pytest

from core import config
from infrastructure.ml.demand import DemandService, week_key

PROFESSIONS = {'Business Analyst', 'Cloud Engineer', 'Data Analyst', 'Data Engineer',
               'Data Scientist', 'Machine Learning Engineer', 'Software Engineer'}


def load_table() -> dict:
    with config.DEMAND_SCORES_PATH.open(encoding='utf-8') as source:
        return json.load(source)


def test_every_day_of_a_leap_year_has_plausible_scores_for_every_profession():
    table = load_table()
    day = date(2024, 1, 1)
    while day.year == 2024:
        scores = table[week_key(day)]
        assert set(scores) == PROFESSIONS
        for value in scores.values():
            assert 0 <= value['trend_score'] <= 1.2 and 0 <= value['market_share'] <= 1
        day += timedelta(days=1)


def test_week_key_is_the_sunday_ending_the_2023_week():
    assert week_key(date(2026, 12, 15)) == '2023-12-17'
    assert week_key(date(2026, 12, 17)) == '2023-12-17'
    assert week_key(date(2028, 2, 29)) == week_key(date(2028, 2, 28))


def test_service_returns_the_current_week(monkeypatch):
    monkeypatch.setattr(DemandService, '_today', lambda self: date(2026, 10, 20))
    assert DemandService().get_scores() == load_table()['2023-10-22']


@pytest.mark.parametrize('week', ['2023-02-12', '2023-10-22', '2023-12-31'])
def test_table_matches_training_the_model(week):
    """Regenerate with scripts/precompute_demand.py if this fails after a data or model change."""
    training = pytest.importorskip('infrastructure.ml.demand_training', exc_type=ImportError)
    import pandas as pd

    data, features, parameters, preprocessor = training.load_demand()
    scores = training.compute_week_scores(data, features, parameters, preprocessor, pd.Timestamp(week))
    table = load_table()
    assert scores == table[week] and list(scores) == list(table[week])
