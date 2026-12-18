"""Local user configuration stored in ~/.config/careerflow/config.toml (or %APPDATA% on Windows)."""
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LANGS = ('en', 'ru', 'kk')


def config_path() -> Path:
    if sys.platform == 'win32' and os.environ.get('APPDATA'):
        base = Path(os.environ['APPDATA'])
    elif os.environ.get('XDG_CONFIG_HOME'):
        base = Path(os.environ['XDG_CONFIG_HOME'])
    else:
        base = Path.home() / '.config'
    return base / 'careerflow' / 'config.toml'


@dataclass
class UserConfig:
    lang: str = 'en'
    default_place: str = ''
    api_url: str = ''
    skills: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'UserConfig':
        lang = str(data.get('lang') or 'en').lower()
        if lang not in LANGS:
            lang = 'en'
        place = str(data.get('default_place') or '').lower()
        if place not in {'', 'country', 'remote'}:
            place = ''
        api_url = str(data.get('api_url') or '').strip()
        raw_skills = data.get('skills') or []
        skills = [str(s).strip() for s in raw_skills if str(s).strip()] if isinstance(raw_skills, list) else []
        return cls(lang=lang, default_place=place, api_url=api_url, skills=skills)


def load_config(path: Path | None = None) -> UserConfig:
    target = path or config_path()
    if not target.is_file():
        return UserConfig()
    try:
        data = tomllib.loads(target.read_text(encoding='utf8'))
    except (OSError, tomllib.TOMLDecodeError):
        return UserConfig()
    return UserConfig.from_dict(data if isinstance(data, dict) else {})


def _toml_str(value: str) -> str:
    escaped = value.replace('\\', '\\\\').replace('"', '\\"')
    return f'"{escaped}"'


def save_config(cfg: UserConfig, path: Path | None = None) -> Path:
    target = path or config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    skills_list = ', '.join(_toml_str(s) for s in cfg.skills)
    lines = [
        f'lang = {_toml_str(cfg.lang)}',
        f'default_place = {_toml_str(cfg.default_place)}',
        f'api_url = {_toml_str(cfg.api_url)}',
        f'skills = [{skills_list}]',
        '',
    ]
    target.write_text('\n'.join(lines), encoding='utf8')
    return target
