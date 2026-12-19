"""Verify heavy ML/data libraries are not imported at application startup."""
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from infrastructure.ml.demand import week_key
from utils.python_types import to_python_types


def test_importing_main_does_not_load_heavy_ml_packages():
    backend_dir = Path(__file__).resolve().parents[1]
    code = (
        'import sys, main; '
        'loaded = [m for m in ("numpy", "pandas", "sklearn", "joblib") if m in sys.modules]; '
        'assert not loaded, f"Heavy modules loaded at startup: {loaded}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_demand_week_key_matches_pandas_for_all_days_of_2023_and_leap_day():
    import pandas as pd

    start = date(2023, 1, 1)
    for offset in range(365):
        day = start + timedelta(days=offset)
        expected = pd.Timestamp(2023, day.month, day.day).to_period('W').to_timestamp('W').strftime('%Y-%m-%d')
        assert week_key(day) == expected
    assert week_key(date(2024, 2, 29)) == week_key(date(2023, 2, 28))


def test_to_python_types_converts_numpy_and_nan():
    import numpy as np

    payload = {'a': np.int64(7), 'b': np.float32(2.5), 'c': np.array([1, 2]), 'd': float('nan')}
    assert to_python_types(payload) == {'a': 7, 'b': 2.5, 'c': [1, 2], 'd': None}
