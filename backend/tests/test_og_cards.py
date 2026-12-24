import json
import struct
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from api.routes import site
from application.profession_pages import PAGES_BY_SLUG
from infrastructure import content_store
from ingestion import og_cards


def sample_rows():
    stamp = datetime(2026, 12, 17, 10, tzinfo=timezone.utc)
    rows = []
    for index in range(6):
        rows.append({
            'source': 'hh', 'source_id': f'da-{index}', 'profession': 'Data Analyst',
            'title': 'Junior Data Analyst' if index < 3 else 'Data Analyst',
            'company': f'Company {index}', 'skills': ['sql', 'python', 'power bi'],
            'seniority': 'Entry-level' if index < 3 else None,
            'experience': 'none' if index < 3 else '1-3',
            'location_country': 'KZ' if index % 2 == 0 else None, 'location_city': 'almaty' if index % 2 == 0 else None,
            'is_remote': index % 2 == 1, 'worldwide': False, 'eligible_countries': ['KZ'],
            'salary_min': 400000 + index * 50000, 'salary_max': 500000 + index * 50000,
            'salary_currency': 'KZT', 'salary_period': 'month',
            'url': f'https://hh.kz/vacancy/{index}', 'published_at': stamp,
            'first_seen_at': stamp, 'last_seen_at': stamp,
        })
    for index in range(3):
        rows.append({
            'source': 'freehire', 'source_id': f'qa-{index}', 'profession': 'QA Engineer',
            'title': 'Junior QA Engineer', 'company': f'QA Co {index}', 'skills': ['sql', 'git'],
            'seniority': 'Entry-level', 'experience': 'none', 'location_country': None,
            'is_remote': True, 'worldwide': True, 'eligible_countries': ['KZ'],
            'salary_min': 250000, 'salary_max': 350000, 'salary_currency': 'KZT', 'salary_period': 'month',
            'url': f'https://freehire.me/jobs/qa-{index}', 'published_at': stamp,
            'first_seen_at': stamp, 'last_seen_at': stamp,
        })
    return rows


def test_build_cards_covers_juniors_and_every_profession():
    cards = dict(og_cards.build_cards(sample_rows(), 'KZ'))
    pages = {'home', 'juniors', 'salaries', 'skills', 'cities', *PAGES_BY_SLUG}
    assert pages == site.OG_PAGES and set(cards) == {prefix + page for page in pages for prefix in ('', 'ru-', 'kk-')}
    juniors = cards['juniors']
    assert 'IT vacancies for juniors' in juniors
    assert '>6<' in juniors
    assert 'SQL' in juniors and '100%' in juniors
    assert '₸' in juniors and 'careerflow.live/juniors' in juniors

    analyst = cards['data-analyst']
    assert '<h1>Data Analyst</h1>' in analyst
    assert '>6<' in analyst and '575\u202f000 ₸' in analyst
    assert 'careerflow.live/professions/data-analyst' in analyst

    russian = cards['ru-data-analyst']
    assert '<html lang="ru">' in russian and '<h1>Аналитик данных</h1>' in russian
    assert 'careerflow.live/ru/professions/data-analyst' in russian and 'Open vacancies' not in russian
    assert 'Деректер аналитигі' in cards['kk-data-analyst']

    home = cards['home']
    assert '>9<' in home and 'Data Analyst' in home and home.index('Data Analyst') < home.index('QA Engineer')

    salaries = cards['ru-salaries']
    assert 'Зарплаты в IT в Казахстане' in salaries and '500\u202f000 ₸' in salaries and 'careerflow.live/ru/salaries' in salaries
    assert '>100%<' in cards['skills'] and 'SQL' in cards['skills']
    assert 'Алматы' in cards['ru-cities'] and '>3<' in cards['ru-cities'] and 'Астана' not in cards['ru-cities']

    empty_prof = cards['cloud-engineer']
    assert '<h1>Cloud Engineer</h1>' in empty_prof and 'Too few open postings state a salary' in empty_prof


def test_og_cards_render_exact_1200x630_png_when_chromium_is_available():
    cards = dict(og_cards.build_cards(sample_rows(), 'KZ'))
    subset = [('juniors', cards['juniors']), ('data-analyst', cards['data-analyst'])]
    try:
        rendered = dict(og_cards.render_all(subset))
    except Exception as error:
        pytest.skip(f'no Chromium: {error}')
    for slug in ('juniors', 'data-analyst'):
        png = rendered[slug]
        assert png[:8] == b'\x89PNG\r\n\x1a\n'
        width, height = struct.unpack('>II', png[16:24])
        assert (width, height) == (1200, 630)


def test_og_endpoint_serves_stored_png_falls_back_to_default_and_404s_unknown(tmp_path, monkeypatch, isolated_db):
    fallback = b'\x89PNG\r\n\x1a\nfallback-image'
    stored = b'\x89PNG\r\n\x1a\nstored-juniors-card'
    (tmp_path / 'careerflow-og.png').write_bytes(fallback)
    monkeypatch.setattr(site, 'FRONTEND_BUILD_DIR', tmp_path)

    with TestClient(main.app) as client:
        # Before anything is generated, valid slugs fall back to the shared image.
        before = client.get('/og/juniors.png')
        assert before.status_code == 200
        assert before.headers['content-type'] == 'image/png'
        assert before.content == fallback
        assert 'X-Robots-Tag' not in before.headers

        # Once stored, the generated card is served directly.
        assert content_store.upsert_og_images([('juniors', stored)]) == 1
        after = client.get('/og/juniors.png')
        assert after.status_code == 200
        assert after.content == stored
        assert 'max-age=3600' in after.headers['cache-control']
        assert 'X-Robots-Tag' not in after.headers

        head = client.head('/og/juniors.png')
        assert head.status_code == 200 and head.content == b'' and head.headers['content-length'] == str(len(stored))

        # Another profession without a stored card still falls back cleanly.
        prof = client.get('/og/data-analyst.png')
        assert prof.status_code == 200 and prof.content == fallback

        # A card not translated yet is shown in English, then the generic image.
        assert client.get('/og/ru-juniors.png').content == stored
        assert client.get('/og/kk-home.png').content == fallback
        assert client.get('/og/ru-kk-juniors.png').status_code == 404

        # Unknown slugs return 404 and noindex.
        missing = client.get('/og/not-a-profession.png')
        assert missing.status_code == 404
        assert missing.headers['X-Robots-Tag'] == 'noindex, follow'


def test_seo_json_points_juniors_and_professions_at_valid_og_slugs():
    seo = json.loads((Path(__file__).parents[2] / 'frontend/src/data/seo.json').read_text(encoding='utf8'))
    assert seo['pages']['/']['image'] == f"{seo['origin']}/og/home.png"
    assert seo['pages']['/juniors']['image'] == f"{seo['origin']}/og/juniors.png"
    for page in ('salaries', 'skills', 'cities'):
        assert seo['pages'][f'/{page}']['image'] == f"{seo['origin']}/og/{page}.png"
    for slug in PAGES_BY_SLUG:
        assert seo['pages'][f'/professions/{slug}']['image'] == f"{seo['origin']}/og/{slug}.png"
