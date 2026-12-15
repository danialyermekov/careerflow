"""Market-demand scores per profession, read from a table precomputed for every week of 2023.

The table (models/demand_scores_by_week.json) is produced by scripts/precompute_demand.py,
so the server neither imports LightGBM nor trains a model when it starts.
"""
import json
from datetime import date

import pandas as pd

from core import config


def week_key(today: date) -> str:
    """The Sunday ending the 2023 week with today's month and day (29 February maps to 28)."""
    day = 28 if (today.month, today.day) == (2, 29) else today.day
    week_end = pd.Timestamp(2023, today.month, day).to_period('W').to_timestamp('W')
    return week_end.strftime('%Y-%m-%d')


class DemandService:
    def __init__(self):
        with config.DEMAND_SCORES_PATH.open(encoding='utf-8') as source:
            self.scores_by_week: dict[str, dict] = json.load(source)

    def _today(self) -> date:
        return date.today()

    def get_scores(self) -> dict:
        return self.scores_by_week[week_key(self._today())]
