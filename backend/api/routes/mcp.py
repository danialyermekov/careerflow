"""Hosted Streamable HTTP MCP endpoint (`https://careerflow.live/mcp`) for ChatGPT, Claude.ai, Cursor, and Claude Code."""
from __future__ import annotations

import json

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from api.routes import usage as usage_routes
from api.routes import vacancies as vacancy_routes
from application.mcp_service import handle_jsonrpc_message
from application.usage import daily_ip_visitor
from core.logging import log_failure
from domain.postings import market_day
from infrastructure import database

router = APIRouter(tags=['mcp'])

MCP_CORS_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'POST, GET, DELETE, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version',
    'Access-Control-Expose-Headers': 'Mcp-Session-Id',
}


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get('x-forwarded-for')
    if forwarded:
        first = forwarded.split(',', 1)[0].strip()
        if first:
            return first
    return request.client.host if request.client else 'unknown'


def _is_local(request: Request) -> bool:
    origin = (request.headers.get('origin') or '').lower()
    host = (request.url.hostname or '').lower()
    return 'localhost' in origin or '127.0.0.1' in origin or host in {'localhost', '127.0.0.1'}


@router.options('/mcp', include_in_schema=False)
def mcp_options() -> Response:
    return Response(status_code=204, headers=MCP_CORS_HEADERS)


@router.get('/mcp', include_in_schema=False)
def mcp_get() -> Response:
    """Stateless Streamable HTTP server: server-initiated SSE streams are not used (MCP spec allows 405)."""
    return Response(
        status_code=405,
        headers={**MCP_CORS_HEADERS, 'Allow': 'POST, DELETE, OPTIONS'},
    )


@router.delete('/mcp', include_in_schema=False)
def mcp_delete() -> Response:
    """Stateless session termination acknowledgement."""
    return Response(status_code=204, headers=MCP_CORS_HEADERS)


@router.post('/mcp')
async def mcp_post(request: Request) -> Response:
    """Stateless Streamable HTTP MCP JSON-RPC 2.0 endpoint (read-only KZ/RU market tools, no login)."""
    raw_body = await request.body()
    try:
        payload = json.loads(raw_body.decode('utf-8')) if raw_body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse(
            {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error: invalid JSON.'}},
            status_code=400,
            headers=MCP_CORS_HEADERS,
        )

    ip = _client_ip(request)
    local = _is_local(request)

    def _record_tool(tool_name: str) -> None:
        if local:
            return
        visitor = daily_ip_visitor('mcp', ip, market_day(database.now()))
        usage_routes.tracker.track(visitor, 'mcp_tool', 'mcp', tool_name)

    def _dispatch_one(message: object) -> dict | None:
        try:
            return handle_jsonrpc_message(
                message,
                get_history=vacancy_routes._history,
                get_postings=vacancy_routes._postings,
                get_juniors=vacancy_routes._junior_summary,
                get_analytics=vacancy_routes._analytics,
                on_tool_call=_record_tool,
                now_fn=database.now,
            )
        except (SQLAlchemyError, RuntimeError) as error:
            log_failure('Remote MCP', error)
            req_id = message.get('id') if isinstance(message, dict) else None
            return {
                'jsonrpc': '2.0',
                'id': req_id,
                'error': {'code': -32603, 'message': 'Market data is temporarily unavailable.'},
            }

    if isinstance(payload, list):
        if not payload:
            return JSONResponse(
                {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Empty batch.'}},
                status_code=400,
                headers=MCP_CORS_HEADERS,
            )
        responses = [res for msg in payload if (res := _dispatch_one(msg)) is not None]
        if not responses:
            return Response(status_code=202, headers=MCP_CORS_HEADERS)
        return JSONResponse(responses, status_code=200, headers=MCP_CORS_HEADERS)

    result = _dispatch_one(payload)
    if result is None:
        return Response(status_code=202, headers=MCP_CORS_HEADERS)
    return JSONResponse(result, status_code=200, headers=MCP_CORS_HEADERS)
