"""Read-only remote MCP server over Streamable HTTP (JSON-RPC 2.0) backed directly by in-process market services.

Exposes the public KZ/RU market tools without login or local state so ChatGPT (Apps & Connectors),
Claude.ai (Custom Connectors), Cursor, and Claude Code (`--transport http`) connect directly to
`https://careerflow.live/mcp` with zero loopback HTTP overhead and zero extra runtime dependencies.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from application.market_analytics import MarketAnalytics
from application.market_history import MarketHistory
from application.market_vacancies import MarketVacancies
from application.mcp_catalog import MCP_TOOLS, SERVER_INSTRUCTIONS, TOOL_NAMES
from application.mcp_tools import execute_tool
from core.logging import log_failure

SUPPORTED_PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
DEFAULT_PROTOCOL = '2025-03-26'
SERVER_INFO = {'name': 'careerflow', 'version': '0.5.3'}


def _rpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': req_id, 'result': result}


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': code, 'message': message}}


def handle_jsonrpc_message(
    msg: Any,
    *,
    get_history: Callable[[str], MarketHistory],
    get_postings: Callable[[str], MarketVacancies],
    get_analytics: Callable[[str], MarketAnalytics] | None = None,
    on_tool_call: Callable[[str], None] | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request/notification. Returns None for notifications (HTTP 202)."""
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return _rpc_error(msg.get('id') if isinstance(msg, dict) else None, -32600, 'Invalid JSON-RPC 2.0 request.')

    method = msg['method']
    raw_params = msg.get('params')
    params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
    has_id = 'id' in msg
    req_id = msg.get('id')

    # JSON-RPC notifications carry no `id` and expect no response body (HTTP 202).
    if not has_id or method.startswith('notifications/'):
        return None

    if method == 'initialize':
        client_ver = str(params.get('protocolVersion') or DEFAULT_PROTOCOL)
        chosen_ver = client_ver if client_ver in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
        return _rpc_result(req_id, {
            'protocolVersion': chosen_ver,
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': SERVER_INFO,
            'instructions': SERVER_INSTRUCTIONS,
        })

    if method == 'ping':
        return _rpc_result(req_id, {})

    if method == 'tools/list':
        return _rpc_result(req_id, {'tools': MCP_TOOLS})

    if method == 'tools/call':
        tool_name = params.get('name')
        tool_args = params.get('arguments')
        if not isinstance(tool_name, str) or not tool_name:
            return _rpc_error(req_id, -32602, 'Missing tool `name`.')
        if tool_args is None:
            tool_args = {}
        if not isinstance(tool_args, dict):
            return _rpc_error(req_id, -32602, '`arguments` must be an object.')
        if tool_name not in TOOL_NAMES:
            return _rpc_error(req_id, -32602, f'Unknown tool "{tool_name}".')
        if on_tool_call is not None:
            on_tool_call(tool_name)
        try:
            payload = execute_tool(
                tool_name,
                tool_args,
                get_history=get_history,
                get_postings=get_postings,
                get_analytics=get_analytics,
                now_fn=now_fn,
            )
            return _rpc_result(req_id, {
                'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}],
                'structuredContent': payload,
                'isError': False,
            })
        except (ValueError, TypeError, OverflowError) as err:
            # A tool explains a value it refuses; the rest is Python's own words about a wrong type.
            explained = type(err) is ValueError and not str(err).startswith(('invalid literal', 'cannot convert'))
            if not explained:
                log_failure('MCP tool arguments', err)
            err_payload = {'error': str(err) if explained else 'Invalid argument type. See the tool\'s inputSchema.'}
            return _rpc_result(req_id, {
                'content': [{'type': 'text', 'text': json.dumps(err_payload, ensure_ascii=False)}],
                'structuredContent': err_payload,
                'isError': True,
            })

    return _rpc_error(req_id, -32601, f'Method not found: {method}')
