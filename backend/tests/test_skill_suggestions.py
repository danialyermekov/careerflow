"""The profile form suggests every skill the collector recognises (frontend/src/data/skills.js)."""
import re
from pathlib import Path

from ingestion.classify import SKILL_PATTERNS

SUGGESTIONS = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'data' / 'skills.js'


def test_form_suggestions_list_every_canonical_skill():
    listed = re.findall(r"'([^']+)'", SUGGESTIONS.read_text(encoding='utf-8').split('[', 1)[1])
    assert sorted(listed) == sorted(SKILL_PATTERNS)
