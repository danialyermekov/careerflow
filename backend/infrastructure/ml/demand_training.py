"""Offline demand scoring: trains LightGBM on 2023 postings up to a week and scores each profession.

Only scripts/precompute_demand.py and tests import this module; the web app reads the
precomputed table instead, so LightGBM is an optional `train` dependency.
"""
import json

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from core import config
from infrastructure.ml.features import demand_features


def load_demand():
    data = pd.read_csv(config.VACANCY_DATA_PATH)
    data['job_posted_date'] = pd.to_datetime(data['job_posted_date'])
    with config.LASSO_FEATURES.open() as source:
        features = json.load(source)
    with config.DEMAND_MODEL_PARAMS.open() as source:
        parameters = json.load(source)
    return data, features, parameters, joblib.load(config.PREPROCESSOR_PATH_DEMAND)


def prepare_demand_model(data, features, parameters, preprocessor, prediction_date):
    training = demand_features(data[data['job_posted_date'] <= prediction_date].copy()).dropna()
    transformed = preprocessor.transform(training.drop(columns=['vacancy_count']))
    model = LGBMRegressor(**parameters, verbose=-1)
    model.fit(transformed[features], training['vacancy_count'])
    return model


def compute_week_scores(data, features, parameters, preprocessor, prediction_date) -> dict:
    """Scores for one week, as the former DemandService computed them when started that week."""
    model = prepare_demand_model(data, features, parameters, preprocessor, prediction_date)
    df_features = demand_features(data[data['job_posted_date'] <= prediction_date].copy()).dropna()
    last_rows = df_features.sort_values('job_posted_date').groupby('job_title_unified').tail(1)
    preds = model.predict(preprocessor.transform(last_rows)[features])
    predicted = dict(zip(last_rows['job_title_unified'].values, np.maximum(preds, 0)))
    max_vacancies = data.groupby('job_title_unified')['vacancy_count'].max().to_dict()
    total = sum(predicted.values()) or 1
    scores = {
        profession: {
            'trend_score': float(round(value / max_vacancies.get(profession, 1), 3)),
            'market_share': float(round(value / total, 3)),
            'predicted_vacancies': int(round(value)),
        }
        for profession, value in predicted.items()
    }
    return dict(sorted(scores.items(), key=lambda item: item[1]['trend_score'], reverse=True))
