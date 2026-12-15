"""Disk loading of runtime artifacts, separate from inference."""
import json

import joblib
import pandas as pd

from core import config


def load_skill_matcher():
    return (joblib.load(config.VECTORIZER_PATH), joblib.load(config.PROFESSION_VECTORS_PATH),
            joblib.load(config.PROFESSION_NAMES_PATH))


def load_courses():
    with config.ROADMAP_PATH.open() as source:
        profiles = json.load(source)
    return pd.read_csv(config.COURSES_PATH), profiles

