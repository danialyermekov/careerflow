"""The profile form suggests every skill the collector recognises (frontend/src/data/skills.js)."""
import re
from pathlib import Path

from ingestion.classify import SKILL_PATTERNS

SUGGESTIONS = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'data' / 'skills.js'


def test_form_suggestions_list_every_canonical_skill():
    listed = re.findall(r"'([^']+)'", SUGGESTIONS.read_text(encoding='utf-8').split('[', 1)[1])
    assert sorted(listed) == sorted(SKILL_PATTERNS)


def test_the_form_never_suggests_or_rewrites_to_a_skill_the_server_does_not_know():
    from application.vacancy_matches import canonical_skills, unrecognized_skills
    form = (SUGGESTIONS.parents[1] / 'pages' / 'Form.jsx').read_text(encoding='utf-8')
    extra = re.findall(r"'([^']+)'", form.split('EXTRA_SUGGESTIONS = [', 1)[1].split(']', 1)[0])
    assert len(extra) > 40 and unrecognized_skills(extra) == []
    synonyms = dict(re.findall(r"'([^']+)': '([^']+)'", (SUGGESTIONS.parent / 'skillSynonyms.js').read_text(encoding='utf-8')))
    assert len(synonyms) > 30
    for typed, label in synonyms.items():
        assert canonical_skills([typed]) == canonical_skills([label]) != set(), typed


def test_unknown_skills_are_named():
    from application.vacancy_matches import unrecognized_skills
    assert unrecognized_skills(['Python', 'asdkjhasd', 'Питон', ' докер ', 'Фигма', 'эксель', 'ведение переговоров']) == [
        'asdkjhasd', 'ведение переговоров']
