import pytest

from careerflow_cli.config import UserConfig, load_config, save_config
from careerflow_cli.i18n import fmt_short_day
from careerflow_cli.professions import (
    ProfessionNotFoundError,
    normalize_place,
    profession_slug,
    resolve_profession,
)


def test_profession_resolution_handles_case_aliases_and_local_names():
    assert resolve_profession('data analyst') == 'Data Analyst'
    assert resolve_profession('DA') == 'Data Analyst'
    assert resolve_profession('аналитик данных') == 'Data Analyst'
    assert resolve_profession('Деректер аналитигі') == 'Data Analyst'
    assert resolve_profession('devops') == 'Cloud Engineer'
    assert resolve_profession('1с') == '1C Developer'
    assert resolve_profession('ui-ux-designer') == 'UI/UX Designer'
    assert profession_slug('UI/UX Designer') == 'ui-ux-designer'


def test_unknown_profession_suggests_close_matches():
    with pytest.raises(ProfessionNotFoundError) as exc:
        resolve_profession('data analist')
    assert 'Data Analyst' in exc.value.suggestions
    assert 'Did you mean' in str(exc.value)


def test_normalize_place_accepts_kz_and_kazakhstan():
    assert normalize_place('KZ') == 'country'
    assert normalize_place('kazakhstan') == 'country'
    assert normalize_place('country') == 'country'
    assert normalize_place('REMOTE') == 'remote'
    assert normalize_place(None) is None
    with pytest.raises(ValueError, match='Unknown place'):
        normalize_place('mars')


def test_config_roundtrip_and_date_formatting(tmp_path):
    target = tmp_path / 'config.toml'
    cfg = UserConfig(lang='ru', default_place='country', api_url='http://127.0.0.1:8000', skills=['python', 'sql'])
    save_config(cfg, target)
    loaded = load_config(target)
    assert loaded == cfg
    assert fmt_short_day('2026-12-17', 'en') == '17 Dec'
    assert fmt_short_day('2026-12-17', 'ru') == '17 дек'
    assert fmt_short_day('2026-12-17', 'kk') == '17 жел'
