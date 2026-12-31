"""Stable Uvicorn entrypoint and composition root."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api.errors import register_error_handlers
from api.schemas.responses import ErrorResponse
from api.routes import ai, applications, cli_auth, community, learning, mcp, recommendations, saved_searches, site, telegram, usage, vacancies
from application.runtime import Runtime
from core.config import CORS_ORIGINS
from core.settings import get_settings
from core.security import PublicRequestLimits
from infrastructure import database


@asynccontextmanager
async def lifespan(app: FastAPI):
    if get_settings().warm_up_on_start:
        app.state.runtime.warm_up_in_background()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title='CareerFlow API', lifespan=lifespan, responses={
        status: {'model': ErrorResponse} for status in (400, 401, 403, 404, 413, 422, 429, 500, 503)
    })
    database.use_web_limits()
    app.state.runtime = Runtime()
    app.state.runtime.open_postings = vacancies.open_postings
    app.state.runtime.warm_up_last = vacancies.warm_up_markets
    app.middleware('http')(site.indexing_and_canonical_host)
    register_error_handlers(app)
    app.add_middleware(PublicRequestLimits)
    class _SiteCORSMiddleware:
        """Site CORS applies to the API except /mcp, which answers browser MCP clients with its own headers."""
        def __init__(self, asgi_app):
            self.app = asgi_app
            self.cors = CORSMiddleware(
                app=asgi_app, allow_origins=CORS_ORIGINS, allow_credentials=True,
                allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
                allow_headers=['Content-Type', 'Authorization', 'X-Guest-Token', 'X-Visitor', 'X-Demo-Session',
                               'X-Filename', 'X-LLM-Provider', 'X-LLM-API-Key'],
                expose_headers=['Server-Timing'],
            )

        async def __call__(self, scope, receive, send):
            if scope['type'] == 'http' and scope['path'] == '/mcp':
                return await self.app(scope, receive, send)
            return await self.cors(scope, receive, send)

    app.add_middleware(_SiteCORSMiddleware)
    # Pages and JSON; the built scripts and styles are already compressed (site._file). Level 5 is within a few percent
    # of 9 and several times faster.
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)
    app.include_router(site.health_router)
    app.include_router(recommendations.router)
    app.include_router(ai.router)
    app.include_router(community.router)
    app.include_router(vacancies.router)
    app.include_router(usage.router)
    app.include_router(learning.router)
    app.include_router(telegram.router)
    app.include_router(applications.router)
    app.include_router(saved_searches.router)
    app.include_router(cli_auth.router)
    app.include_router(mcp.router)
    app.include_router(site.frontend_router)
    return app


app = create_app()
