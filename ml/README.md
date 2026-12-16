# Research notebooks

Experiments from the first version of CareerFlow. The running site does not import anything from this folder; it is kept for reference.

| Folder | What it contains |
| --- | --- |
| [classification](classification) | CatBoost profile classifier trained on synthetic profiles. Removed from the app because synthetic labels do not reflect real hiring; see its README for the metrics. |
| [demand-prediction](demand-prediction) | LightGBM demand forecasts from 2023 weekly vacancy data. The app keeps a precomputed copy only as a fallback when the vacancy database is unavailable. |
| [skills-and-courses](skills-and-courses) | TF-IDF skill matching and the course catalog preparation (`backend/data/all_courses.csv`). |

Each folder has its own `pyproject.toml`; run `uv sync` inside it.
