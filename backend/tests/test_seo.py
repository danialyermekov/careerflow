import base64
import gzip
import hashlib
import pytest
from fastapi.testclient import TestClient
import main
from api.routes import site


@pytest.fixture
def built_client(tmp_path, monkeypatch):
    for page in site.PUBLIC_PAGES:
        directory = tmp_path / page
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'index.html').write_text(f'<html><h1>Public {page or "home"}</h1></html>', encoding='utf8')
    (tmp_path / 'app-shell.html').write_text('<meta name="robots" content="noindex, follow"><div id="root"></div>', encoding='utf8')
    (tmp_path / 'robots.txt').write_text('User-agent: *\nAllow: /\nSitemap: https://careerflow.live/sitemap.xml\n')
    (tmp_path / 'sitemap.xml').write_text('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>')
    (tmp_path / 'static/js').mkdir(parents=True)
    (tmp_path / 'static/js/main.123abc.js').write_text('console.log("public bundle")')
    (tmp_path / 'sqljs').mkdir()
    (tmp_path / 'sqljs/sql-wasm.wasm').write_bytes(b'\0asm')
    (tmp_path / 'python').mkdir()
    (tmp_path / 'python/worker.js').write_text('self.onmessage = () => {}', encoding='utf8')
    monkeypatch.setattr(site, 'FRONTEND_BUILD_DIR', tmp_path)
    with TestClient(main.app) as client:
        yield client


@pytest.mark.parametrize('page', sorted(site.PUBLIC_PAGES))
def test_public_initial_response_is_accessible_without_auth(built_client, page):
    response = built_client.get('/' + page + '?utm_source=qa')
    assert response.status_code == 200
    assert 'text/html' in response.headers['content-type']
    assert '<h1>Public ' in response.text
    assert 'X-Robots-Tag' not in response.headers
    assert 'no-cache' in response.headers['cache-control']
    head = built_client.head('/' + page)
    assert head.status_code == 200 and head.content == b''
    if page:
        redirect = built_client.get('/' + page + '/', follow_redirects=False)
        assert redirect.status_code == 308
        assert redirect.headers['location'] == 'http://testserver/' + page


def test_pages_run_only_their_own_scripts_and_cannot_be_framed(built_client, tmp_path):
    site.page_policy.cache_clear()
    script = "document.documentElement.dataset.theme = 'dark'"
    (tmp_path / 'app-shell.html').write_text(f'<script>{script}</script><script type="module" src="/static/js/main.js"></script>', encoding='utf8')
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    for path in ('/', '/market', '/cli'):
        headers = built_client.get(path, headers={'Accept': 'text/html'}).headers
        policy = headers['content-security-policy']
        assert f"script-src 'self' 'sha256-{digest}' " in policy and 'unsafe-inline' not in policy and "frame-ancestors 'none'" in policy
        assert headers['x-frame-options'] == 'DENY'
    # The practice worker loads its engine from a CDN under its own policy, and so do FastAPI's pages about the API.
    for path in ('/python/worker.js', '/docs', '/health'):
        headers = built_client.get(path).headers
        assert 'content-security-policy' not in headers and headers['x-content-type-options'] == 'nosniff'
    assert 'strict-transport-security' not in headers
    live = built_client.get('https://careerflow.live/health').headers
    assert live['strict-transport-security'] == 'max-age=15552000'


@pytest.mark.parametrize('path', ['/not-a-page', '/api/missing', '/static/missing.js', '/app-shell.html', '/about/index.html', '/.env', '/build/index.html', '/static/%2e%2e/app-shell.html', '/en/not-a-page', '/en/ru/market'])
def test_unknown_routes_and_unlisted_files_are_real_404(built_client, path):
    response = built_client.get(path)
    assert response.status_code == 404
    assert response.headers['X-Robots-Tag'] == 'noindex, follow'


@pytest.mark.parametrize('path,expected', [
    ('/en', '/'),
    ('/en/', '/'),
    ('/en/market?country=ru', '/market?country=ru'),
    ('/en/professions/data-analyst/', '/professions/data-analyst'),
    ('/en/professions/compare?a=1', '/professions/compare?a=1'),
])
def test_english_prefix_redirects_to_unprefixed_url(built_client, path, expected):
    response = built_client.get(path, follow_redirects=False)
    assert response.status_code == 308
    assert response.headers['location'].endswith(expected)


def test_unknown_browser_html_route_serves_404_app_shell(built_client):
    html_headers = {'Accept': 'text/html,application/xhtml+xml'}
    response = built_client.get('/not-a-page', headers=html_headers)
    assert response.status_code == 404
    assert 'text/html' in response.headers['content-type']
    assert '<div id="root"></div>' in response.text
    assert response.headers['X-Robots-Tag'] == 'noindex, follow'
    for non_page in ['/api/missing', '/static/missing.js', '/app-shell.html']:
        asset_res = built_client.get(non_page, headers=html_headers)
        assert asset_res.status_code == 404
        assert 'application/json' in asset_res.headers['content-type']


def test_robots_sitemap_and_hashed_assets(built_client):
    robots = built_client.get('/robots.txt')
    assert robots.status_code == 200 and robots.headers['content-type'].startswith('text/plain')
    assert 'Allow: /' in robots.text and 'Disallow: /static' not in robots.text
    sitemap = built_client.get('/sitemap.xml')
    assert sitemap.status_code == 200 and sitemap.headers['content-type'].startswith('application/xml')
    from xml.etree import ElementTree
    assert ElementTree.fromstring(sitemap.text).tag.endswith('urlset')
    bundle = built_client.get('/static/js/main.123abc.js')
    assert 'immutable' in bundle.headers['cache-control']


@pytest.mark.parametrize('path', ['/?code=qa-code', '/?error=access_denied', '/auth/callback?code=qa-code',
                                  '/professions/compare?p=data-analyst,data-engineer', '/ru/professions/compare?p=data-analyst,qa-engineer'])
def test_callback_shell_is_noindex_and_not_cached(built_client, path):
    response = built_client.get(path)
    assert response.status_code == 200
    assert 'noindex' in response.text
    assert response.headers['X-Robots-Tag'] == 'noindex, follow'
    assert response.headers['cache-control'] == 'no-store'
    assert 'Public home' not in response.text
    assert 'professions/compare' not in site.PUBLIC_PAGES


def test_private_api_stays_protected_and_noindex(built_client):
    for path in ['/account', '/recommendation/history', '/recommendation/unknown/state']:
        response = built_client.get(path)
        assert response.status_code in {401, 404}
        assert response.headers['X-Robots-Tag'] == 'noindex, follow'
        assert response.headers['cache-control'] == 'no-store'


@pytest.mark.parametrize('origin', ['http://careerflow.live', 'http://www.careerflow.live', 'https://www.careerflow.live'])
def test_preferred_domain_and_scheme_redirect_once(built_client, origin):
    response = built_client.get(origin + '/about?utm_source=qa', follow_redirects=False)
    assert response.status_code == 308
    assert response.headers['location'] == 'https://careerflow.live/about?utm_source=qa'
    assert built_client.get(response.headers['location'], follow_redirects=False).status_code == 200


def test_untrusted_forwarded_scheme_cannot_override_redirect(built_client):
    response = built_client.get('http://careerflow.live/about', headers={'X-Forwarded-Proto': 'https'}, follow_redirects=False)
    assert response.status_code == 308


def test_practice_sql_engine_is_served_as_webassembly(built_client):
    response = built_client.get('/sqljs/sql-wasm.wasm')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/wasm'
    assert built_client.get('/sqljs/missing.js').status_code == 404
    worker = built_client.get('/python/worker.js')
    assert worker.status_code == 200
    assert built_client.get('/python/missing.js').status_code == 404


def _posting(title, profession='Data Analyst', **extra):
    from datetime import datetime, timezone
    seen = datetime(2026, 12, 18, 3, tzinfo=timezone.utc)
    return {'title': title, 'company': f'Co {title}', 'url': f'https://hh.kz/vacancy/{title}', 'source': 'hh',
            'profession': profession, 'skills': ['sql', 'python'], 'location_country': 'KZ', 'seniority': None,
            'salary_min': None, 'salary_max': None, 'salary_currency': None, 'salary_period': None,
            'published_at': seen, 'first_seen_at': seen, 'last_seen_at': seen, 'is_remote': False,
            'worldwide': False, **extra}


@pytest.fixture
def market_pages(built_client, tmp_path, monkeypatch):
    from api.routes import vacancies
    for page in ('market', 'juniors', 'professions', 'professions/data-analyst', 'ru/market', 'kk/professions/data-analyst'):
        (tmp_path / page / 'index.html').write_text(
            '<html><head><title>x</title></head><body><div id="root"><main><header><h1>Public page</h1></header>'
            '<div class="skeleton"></div></main></div></body></html>', encoding='utf8')
    rows = [_posting('Analyst <b>1</b>', seniority='Entry-level'), _posting('Analyst 2', location_country=None,
            is_remote=True), _posting('QA 1', profession='QA Engineer', skills=['selenium'])]
    monkeypatch.setattr(vacancies.market_vacancies, 'load', lambda profession: rows)
    monkeypatch.setattr(vacancies.market_vacancies, '_cache', {})
    monkeypatch.setattr(site, '_figures', {})
    return built_client


def test_market_pages_carry_live_figures_for_crawlers(market_pages):
    page = market_pages.get('/market').text
    assert '<section class="marketSummary"' in page and page.index('</header>') < page.index('marketSummary')
    assert '3 IT vacancies were open to residents of Kazakhstan: 2 in Kazakhstan and 1 remote' in page
    assert '<a href="/professions/data-analyst">Data Analyst</a>: 2 open' in page
    assert 'SQL: 67% of vacancies' in page
    assert 'Analyst &lt;b&gt;1&lt;/b&gt;' in page and '<b>1</b>' not in page
    assert '"@type": "Dataset"' in page and '</script></head>' in page
    profession = market_pages.get('/professions/data-analyst').text
    assert '2 Data Analyst vacancies were open to residents of Kazakhstan; 1 of them were open to juniors' in profession
    assert 'QA 1' not in profession
    juniors = market_pages.get('/juniors').text
    assert '1 of 3 open IT vacancies in Kazakhstan were open to juniors' in juniors
    assert '<a href="/professions/qa-engineer">QA Engineer</a>' in market_pages.get('/professions').text
    assert 'marketSummary' not in market_pages.get('/about').text


def test_market_pages_fall_back_to_the_built_page_when_data_fails(market_pages, monkeypatch):
    from api.routes import vacancies

    def broken(profession):
        raise RuntimeError('database unavailable')
    monkeypatch.setattr(vacancies.market_vacancies, 'load', broken)
    response = market_pages.get('/market')
    assert response.status_code == 200 and 'marketSummary' not in response.text and '<h1>Public page</h1>' in response.text


def test_russian_and_kazakh_pages_are_served_with_figures_in_their_language(market_pages):
    assert {'ru', 'kk', 'ru/market', 'kk/professions/qa-engineer'} <= site.PUBLIC_PAGES
    page = market_pages.get('/ru/market').text
    assert ': 3, из них в Казахстане: 2, удалённых: 1.' in page
    assert '<a href="/ru/professions/data-analyst">Аналитик данных</a>' in page
    assert '"inLanguage": "ru"' in page and 'SQL: 67% вакансий' in page
    kazakh = market_pages.get('/kk/professions/data-analyst').text
    assert '«Деректер аналитигі» бойынша 2 бос орын ашық болды' in kazakh
    assert market_pages.get('/ru/nowhere').status_code == 404


def test_built_files_are_served_compressed_cached_and_not_sent_twice(client, tmp_path, monkeypatch):
    monkeypatch.setattr(site, 'FRONTEND_BUILD_DIR', tmp_path)
    for folder in ('static/js', 'sqljs', 'python'):
        (tmp_path / folder).mkdir(parents=True)
    script = b'console.log(1);' * 200
    (tmp_path / 'static/js/main.1.js').write_bytes(script)
    (tmp_path / 'static/js/main.1.js.br').write_bytes(b'brotli bytes')
    (tmp_path / 'static/js/main.1.js.gz').write_bytes(gzip.compress(script))
    (tmp_path / 'sqljs/sql-wasm.wasm').write_bytes(b'wasm' * 500)
    (tmp_path / 'python/worker.js').write_text('x')

    def get(path, **headers):
        with client.stream('GET', path, headers={'Accept-Encoding': 'identity', **headers}) as response:
            return response, b''.join(response.iter_raw())
    plain, body = get('/static/js/main.1.js')
    assert body == script and 'content-encoding' not in plain.headers and 'Accept-Encoding' in plain.headers['vary']
    brotli, body = get('/static/js/main.1.js', **{'Accept-Encoding': 'gzip, deflate, br'})
    assert body == b'brotli bytes' and brotli.headers['content-encoding'] == 'br'
    assert 'javascript' in brotli.headers['content-type'] and 'immutable' in brotli.headers['cache-control']
    gzipped, body = get('/static/js/main.1.js', **{'Accept-Encoding': 'gzip'})
    assert gzip.decompress(body) == script and gzipped.headers['content-encoding'] == 'gzip'

    # The practice engines stay in the browser's cache; past its age, an unchanged one is not sent again.
    for path in ('/sqljs/sql-wasm.wasm', '/python/worker.js'):
        first, _ = get(path)
        assert first.headers['cache-control'] == 'public, max-age=3600'
        again, body = get(path, **{'If-None-Match': 'W/' + first.headers['etag']})
        assert again.status_code == 304 and body == b'' and again.headers['etag'] == first.headers['etag']
        assert again.headers['cache-control'] == 'public, max-age=3600'
    # Whatever has no compressed copy is compressed on the way.
    wasm, body = get('/sqljs/sql-wasm.wasm', **{'Accept-Encoding': 'gzip'})
    assert wasm.headers['content-type'] == 'application/wasm' and gzip.decompress(body) == b'wasm' * 500
