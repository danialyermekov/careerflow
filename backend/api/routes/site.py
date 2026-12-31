import base64
import hashlib
import json
import re
import time
from functools import lru_cache
from mimetypes import guess_type
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.exc import SQLAlchemyError

from api import auth
from api.routes import usage as usage_routes
from api.schemas.responses import StatusResponse
from application import ai_trial
from application import seo_summary
from application.city_pages import MARKET_OF_CITY
from application.profession_pages import PAGES_BY_SLUG
from application.skill_pages import SKILLS_BY_SLUG
from application.usage import daily_ip_visitor
from core.settings import get_settings
from domain.postings import market_day
from infrastructure import content_store, database, tables

FRONTEND_BUILD_DIR = get_settings().frontend_build_dir.resolve()
ENGLISH_PAGES = {
    '', 'about', 'feedback', 'changelog', 'roadmap', 'market', 'learn', 'learn/python',
    'privacy', 'terms', 'contact', 'disclaimer', 'professions', 'juniors', 'skills', 'cities', 'salaries', 'tools',
} | {f'professions/{slug}' for slug in PAGES_BY_SLUG} | {f'skills/{slug}' for slug in SKILLS_BY_SLUG} | {f'cities/{slug}' for slug in MARKET_OF_CITY}
# Every public page also exists in Russian and Kazakh under /ru and /kk (frontend/src/data/seoLocalized.js).
PUBLIC_PAGES = ENGLISH_PAGES | {f'{lang}/{page}'.rstrip('/') for lang in ('ru', 'kk') for page in ENGLISH_PAGES}
NOINDEX_SPA_PAGES = frozenset({'auth/callback', 'professions/compare', 'ru/professions/compare', 'kk/professions/compare'})
CANONICAL_ORIGIN = get_settings().canonical_origin
PUBLIC_ASSETS = {
    'robots.txt', 'sitemap.xml', 'favicon.ico', 'favicon-16x16.png', 'favicon-32x32.png',
    'favicon-48x48.png', 'apple-touch-icon.png', 'icon-192.png', 'icon-512.png', 'careerflow-og.png', 'manifest.json',
}
# sqljs/, sql/ and python/ hold the browser practice engines and their Web Workers.
ASSET_PREFIXES = ('static/', 'branding/', 'sqljs/', 'sql/', 'python/')
OG_PAGES = frozenset({'home', 'juniors', 'salaries', 'skills', 'cities', *PAGES_BY_SLUG})  # ingestion.og_cards draws them
health_router = APIRouter()
frontend_router = APIRouter()


@lru_cache(maxsize=4)
def page_policy(build: Path) -> str:
    """What a page of the site may run: the scripts of the site itself, the one written into the page (it sets the theme before
    the first paint) and Cloudflare's visit counter. Text of a stranger that got into a page then runs nothing: the browser keeps
    the visitor's sign-in and AI key. Nobody may show the site inside their own page, where a covered button could be pressed."""
    shell = build / 'app-shell.html'
    inline = re.findall(r'<script>(.*?)</script>', shell.read_text(encoding='utf-8'), re.S) if shell.is_file() else []
    own = [f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'" for script in inline]
    scripts = ' '.join(["'self'", *own, 'https://static.cloudflareinsights.com'])
    return '; '.join((f'script-src {scripts}', "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"))


def protect(request: Request, response: Response) -> None:
    headers = response.headers
    headers['X-Content-Type-Options'] = 'nosniff'
    headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    if request.url.scheme == 'https' and request.url.hostname == 'careerflow.live':
        headers['Strict-Transport-Security'] = 'max-age=15552000'
    if headers.get('content-type', '').startswith('text/html'):
        headers['X-Frame-Options'] = 'DENY'
        headers['Permissions-Policy'] = 'camera=(), geolocation=(), microphone=(self)'
        if request.url.path not in API_DOCS:
            headers['Content-Security-Policy'] = page_policy(FRONTEND_BUILD_DIR)


API_DOCS = frozenset({'/docs', '/docs/oauth2-redirect', '/redoc'})  # FastAPI's own pages load their scripts from a CDN


async def indexing_and_canonical_host(request: Request, call_next):
    if request.url.hostname in {'careerflow.live', 'www.careerflow.live'} and (
        request.url.hostname != 'careerflow.live' or request.url.scheme != 'https'
    ):
        target = CANONICAL_ORIGIN + request.url.path
        if request.url.query:
            target += '?' + request.url.query
        return RedirectResponse(target, status_code=308)
    response = await call_next(request)
    protect(request, response)
    if request.url.path.startswith('/market/') and response.status_code == 200:
        ua = (request.headers.get('user-agent') or '').strip()
        if ua.lower().startswith('careerflow-cli/'):
            version_token = ua.split()[0][:100]
            host = (request.url.hostname or '').lower()
            if host not in {'localhost', '127.0.0.1'}:
                ip = request.client.host if request.client else ''
                visitor = daily_ip_visitor('cli', ip, market_day(database.now()))
                usage_routes.tracker.track(visitor, 'cli_market', 'market', version_token)
    path = request.url.path.strip('/')
    public = path in PUBLIC_PAGES and request.method in {'GET', 'HEAD'}
    asset = path.startswith((*ASSET_PREFIXES, 'og/')) or path in PUBLIC_ASSETS
    if (not public and not asset) or response.status_code >= 400 or {'code', 'error'} & request.query_params.keys():
        response.headers['X-Robots-Tag'] = 'noindex, follow'
        response.headers['Cache-Control'] = 'no-store'
        if market_data(request) and response.status_code == 200 and not {'code', 'error'} & request.query_params.keys():
            response.headers['Cache-Control'] = MARKET_CACHE
    return response


# Market data changes once a day after the collector and is the same for everyone, so browsers and any CDN in front
# may reuse a response for five minutes and serve a stale one for ten more while they refetch it.
MARKET_CACHE = 'public, max-age=300, stale-while-revalidate=600'


def market_data(request: Request) -> bool:
    return request.method in {'GET', 'HEAD'} and request.url.path.startswith('/market/') and \
        'authorization' not in request.headers


@health_router.get('/health', response_model=StatusResponse)
async def health():  # not a thread of the pool: the host restarts a busy site whose check waits in its queue
    return {'status': 'ok'}


@health_router.head('/health', include_in_schema=False)
async def health_head():
    return Response(status_code=200)


@health_router.get('/ready', response_model=StatusResponse)
def ready():
    with database.get_connection() as conn:
        conn.execute(tables.users.select().limit(0))
        conn.execute(tables.feedback.select().limit(0))
        conn.execute(tables.feedback_votes.select().limit(0))
        if ai_trial.settings()[0]:
            for table in (tables.ai_trial_usage, tables.ai_trial_budget, tables.ai_trial_ip):
                conn.execute(table.select().limit(0))
        if get_settings().telegram_bot_token.get_secret_value():
            conn.execute(tables.telegram_subscriptions.select().limit(0))
    if not auth.SUPABASE_URL or not auth.SUPABASE_PUBLISHABLE_KEY:
        raise HTTPException(503, 'Authentication is not configured.')
    return {'status': 'ready'}


def _get_frontend_asset(full_path: str) -> Path | None:
    if '..' in Path(full_path).parts or '\\' in full_path:
        return None
    candidate = (FRONTEND_BUILD_DIR / full_path).resolve()
    try:
        candidate.relative_to(FRONTEND_BUILD_DIR)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _file(request: Request, path: Path, headers: dict, media_type: str | None = None) -> Response:
    """The file, or 304 when the browser has it. The build puts a .br and a .gz next to the large ones
    (frontend/scripts/compress.cjs), so nothing is compressed while a visitor waits."""
    media_type = media_type or guess_type(path.name)[0]
    accepted = {part.split(';')[0].strip() for part in request.headers.get('accept-encoding', '').split(',')}
    for encoding, suffix in (('br', '.br'), ('gzip', '.gz')):
        compressed = path.with_name(path.name + suffix)
        if compressed.is_file():
            if encoding in accepted:  # GZipMiddleware adds Vary
                path, headers = compressed, {**headers, 'Content-Encoding': encoding}
                break
    response = FileResponse(path, media_type=media_type, headers=headers, stat_result=path.stat())
    if request.headers.get('if-none-match', '').removeprefix('W/') == response.headers['etag']:
        return Response(status_code=304, headers={**headers, 'ETag': response.headers['etag']})
    return response


def _public_frontend(page: str, request: Request):
    callback = {'code', 'error'} & request.query_params.keys()
    index_path = FRONTEND_BUILD_DIR / ('app-shell.html' if callback else f'{page}/index.html'.lstrip('/'))
    if not index_path.exists():
        raise HTTPException(404, 'Frontend build not found. Build frontend or run it separately.')
    headers = {'Cache-Control': 'no-cache, max-age=0, must-revalidate'}
    # The block counts one market; the page of another one is served without it.
    own_market = seo_summary.market_of(page)
    other_market = request.query_params.get('country', own_market).upper() != own_market
    figures = None if callback or other_market else _market_figures(page)
    if page.count('/') and _is_thin(page):
        headers['X-Robots-Tag'] = 'noindex, follow'
    if figures is None:
        return _file(request, index_path, headers)
    block, dataset = figures
    document = index_path.read_text(encoding='utf-8')
    # After the page heading, inside the prerendered page; React replaces the whole root when it starts.
    if '</header>' in document:
        document = document.replace('</header>', '</header>' + block, 1)
    schema = json.dumps(dataset, ensure_ascii=False).replace('<', '\\u003c')
    document = document.replace('</head>', f'<script type="application/ld+json">{schema}</script></head>', 1)
    return HTMLResponse(document, headers=headers)


def _is_thin(page: str) -> bool:
    from api.routes.vacancies import thin_pages
    base = seo_summary.split_language(page)[1]
    return base.startswith(('skills/', 'cities/', 'professions/')) and base in thin_pages()


def _sitemap() -> Response | None:
    """The built sitemap without the pages `_is_thin` keeps out of the search results; None when it can go as it is."""
    from api.routes.vacancies import thin_pages
    thin = thin_pages()
    path = _get_frontend_asset('sitemap.xml')
    if not thin or path is None:
        return None

    def keep(entry: re.Match) -> str:
        page = entry[1].removeprefix('https://').partition('/')[2]
        return '' if seo_summary.split_language(page)[1] in thin else entry[0]
    text = re.sub(r'\s*<url>\s*<loc>([^<]*)</loc>.*?</url>', keep, path.read_text(encoding='utf-8'), flags=re.S)
    return Response(text, media_type='application/xml', headers={'Cache-Control': 'public, max-age=3600'})


FIGURES_SECONDS = 3600  # the collector runs once a day
_figures: dict[str, tuple[float, tuple[str, dict] | None]] = {}


def _market_figures(page: str) -> tuple[str, dict] | None:
    """The live figures block and Dataset for a market page (application.seo_summary), cached for an hour.
    None for other pages, and when the data cannot be read: the page is then served as built."""
    base = seo_summary.split_language(page)[1]
    if base.split('/')[0] not in {'market', 'juniors', 'professions', 'skills', 'cities', 'salaries'}:
        return None
    cached = _figures.get(page)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    from api.routes.vacancies import open_postings
    country = seo_summary.market_of(page)
    try:
        figures = seo_summary.summary(page, open_postings(None, country), country)
    except (SQLAlchemyError, RuntimeError, OSError):
        return None
    _figures[page] = (time.monotonic() + FIGURES_SECONDS, figures)
    return figures


@frontend_router.api_route('/', methods=['GET', 'HEAD'], include_in_schema=False)
def serve_frontend(request: Request):
    return _public_frontend('', request)


@frontend_router.api_route('/og/{slug}.png', methods=['GET', 'HEAD'], include_in_schema=False)
def serve_og_image(slug: str, request: Request):
    # 'ru-juniors' is the Russian card of /juniors (ingestion.og_cards); until it is drawn the English one is shown.
    page = slug.removeprefix('ru-').removeprefix('kk-')
    if page not in OG_PAGES or slug not in {page, f'ru-{page}', f'kk-{page}'}:
        raise HTTPException(404, 'Preview image not found.')
    png = content_store.get_og_image(slug)
    if png is None and slug != page:
        png = content_store.get_og_image(page)
    if png is not None:
        return Response(content=b'' if request.method == 'HEAD' else png, media_type='image/png',
                        headers={'Cache-Control': 'public, max-age=3600', 'Content-Length': str(len(png))})
    fallback = _get_frontend_asset('careerflow-og.png')
    if fallback:
        return FileResponse(fallback, media_type='image/png', headers={'Cache-Control': 'public, max-age=300'})
    raise HTTPException(404, 'Preview image not found.')


@frontend_router.api_route('/{full_path:path}', methods=['GET', 'HEAD'], include_in_schema=False)
def serve_frontend_routes(full_path: str, request: Request):
    page = full_path.rstrip('/')
    if page == 'en' or page.startswith('en/'):
        rest = '' if page == 'en' else page.removeprefix('en/')
        if rest in ENGLISH_PAGES or (rest in NOINDEX_SPA_PAGES and not rest.startswith(('ru/', 'kk/'))):
            return RedirectResponse(str(request.url.replace(path='/' + rest)), status_code=308)
    if page in PUBLIC_PAGES:
        if full_path.endswith('/'):
            return RedirectResponse(str(request.url.replace(path='/' + page)), status_code=308)
        return _public_frontend(page, request)
    if page in NOINDEX_SPA_PAGES:
        return FileResponse(FRONTEND_BUILD_DIR / 'app-shell.html',
                            headers={'X-Robots-Tag': 'noindex, follow', 'Cache-Control': 'no-store'})
    if full_path == 'sitemap.xml' and (filtered := _sitemap()) is not None:
        return filtered
    allowed = full_path.startswith(ASSET_PREFIXES) or full_path in PUBLIC_ASSETS
    asset_path = _get_frontend_asset(full_path) if allowed else None
    if asset_path:
        cache = 'public, max-age=31536000, immutable' if full_path.startswith('static/') else 'public, max-age=3600'
        media_type = ('application/xml' if full_path == 'sitemap.xml' else 'text/plain' if full_path == 'robots.txt'
                      else 'application/wasm' if full_path.endswith('.wasm') else None)
        return _file(request, asset_path, {'Cache-Control': cache}, media_type)
    accept = request.headers.get('accept', '').lower()
    if (
        'text/html' in accept
        and not full_path.startswith(('api/', 'static/', 'branding/'))
        and '.' not in Path(full_path).name
    ):
        app_shell = FRONTEND_BUILD_DIR / 'app-shell.html'
        if app_shell.is_file():
            return FileResponse(app_shell, status_code=404, media_type='text/html')
    raise HTTPException(404, 'Page or asset not found.')
