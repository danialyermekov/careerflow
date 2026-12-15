"""Regenerate models/demand_scores_by_week.json after changing the vacancy data or demand model.

    uv run --extra train python scripts/precompute_demand.py
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config  # noqa: E402
from infrastructure.ml.demand_training import compute_week_scores, load_demand  # noqa: E402
from infrastructure.ml.features import demand_features  # noqa: E402


MIN_WEEKS_OF_HISTORY = 3


def all_week_ends() -> list[pd.Timestamp]:
    days = pd.date_range('2023-01-01', '2023-12-31')
    return sorted({day.to_period('W').to_timestamp('W') for day in days})


def main() -> None:
    data, features, parameters, preprocessor = load_demand()
    weeks = all_week_ends()
    year_end = compute_week_scores(data, features, parameters, preprocessor, weeks[-1])
    table = {}
    for week in weeks:
        # Until early February the lag features leave fewer than three weeks of complete rows per
        # profession: the model cannot be trained (January) or predicts trend scores far above 1.
        # Those weeks reuse the forecast made from the whole year.
        history = demand_features(data[data['job_posted_date'] <= week].copy()).dropna()
        enough = len(history) >= MIN_WEEKS_OF_HISTORY * history['job_title_unified'].nunique() > 0
        table[week.strftime('%Y-%m-%d')] = (
            compute_week_scores(data, features, parameters, preprocessor, week) if enough else year_end
        )
    with config.DEMAND_SCORES_PATH.open('w', encoding='utf-8', newline='\n') as target:
        json.dump(table, target, indent=1, ensure_ascii=False)
        target.write('\n')
    print(f'Wrote {len(table)} weeks to {config.DEMAND_SCORES_PATH}')


if __name__ == '__main__':
    main()
