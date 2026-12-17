"""HTTP endpoints for CareerFlow CLI device-flow sign-in and connected device management."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from api.auth import require_user
from application import cli_auth
from core.logging import log_failure
from core.settings import get_settings

router = APIRouter()


class CliAuthStartRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_name: Optional[str] = Field(default=None, max_length=120)


class CliAuthPollRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_code: str = Field(min_length=16, max_length=256)


class CliAuthCodeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_code: str = Field(min_length=4, max_length=20)


def _unavailable(error: Exception) -> HTTPException:
    log_failure('CLI auth', error)
    return HTTPException(503, 'CLI authentication is unavailable right now.')


def _require_web_session(request: Request) -> None:
    if getattr(request.state, 'auth_method', None) == 'cli':
        raise HTTPException(403, 'Approve or deny CLI devices from the web interface.')


@router.get('/cli', include_in_schema=False)
def serve_cli_login_page():
    """Serve the SPA shell for `/cli?code=XXXX-XXXX` without touching `api/routes/site.py`."""
    app_shell = get_settings().frontend_build_dir.resolve() / 'app-shell.html'
    if not app_shell.is_file():
        raise HTTPException(404, 'Frontend build not found. Build frontend or run it separately.')
    return FileResponse(
        app_shell,
        headers={'X-Robots-Tag': 'noindex, follow', 'Cache-Control': 'no-store'},
    )


@router.post('/cli/auth/start')
def cli_auth_start(payload: CliAuthStartRequest | None = None):
    """Begin a device-flow sign-in session and return the short code and verification URL."""
    origin = get_settings().canonical_origin
    device_name = payload.device_name if payload else None
    try:
        return cli_auth.start_device_flow(device_name, origin)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None


@router.post('/cli/auth/poll')
def cli_auth_poll(payload: CliAuthPollRequest):
    """Poll the status of a device-flow login; returns a `cf_cli_...` token once approved."""
    try:
        return cli_auth.poll_device_flow(payload.device_code)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None


@router.get('/cli/auth/code/{user_code}')
def cli_auth_code_info(user_code: str, user=Depends(require_user)):
    """Inspect a pending CLI sign-in code for the confirmation screen."""
    try:
        info = cli_auth.get_device_code(user_code)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if info is None:
        raise HTTPException(404, 'Sign-in code not found.')
    return info


@router.post('/cli/auth/approve')
def cli_auth_approve(payload: CliAuthCodeRequest, request: Request, user=Depends(require_user)):
    """Confirm a pending CLI device code for the currently signed-in web user."""
    _require_web_session(request)
    try:
        outcome = cli_auth.approve_device_code(payload.user_code, user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if outcome == 'not_found':
        raise HTTPException(404, 'Sign-in code not found.')
    if outcome == 'expired':
        raise HTTPException(410, 'Sign-in code has expired. Start login again from the terminal.')
    if outcome == 'already_handled':
        raise HTTPException(409, 'Sign-in code was already used.')
    return {'approved': True}


@router.post('/cli/auth/deny')
def cli_auth_deny(payload: CliAuthCodeRequest, request: Request, user=Depends(require_user)):
    """Decline a pending CLI device code."""
    _require_web_session(request)
    try:
        outcome = cli_auth.deny_device_code(payload.user_code)
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if outcome == 'not_found':
        raise HTTPException(404, 'Sign-in code not found.')
    if outcome == 'expired':
        raise HTTPException(410, 'Sign-in code has expired.')
    if outcome == 'already_handled':
        raise HTTPException(409, 'Sign-in code was already used.')
    return {'denied': True}


@router.get('/cli/auth/tokens')
def list_cli_tokens(user=Depends(require_user)):
    """List active CLI devices connected to the current account."""
    try:
        return {'items': cli_auth.list_user_tokens(user['id'])}
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None


@router.delete('/cli/auth/tokens/{token_id}')
def revoke_cli_token(token_id: str, user=Depends(require_user)):
    """Disconnect a specific CLI device."""
    try:
        revoked = cli_auth.revoke_token(token_id, user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    if not revoked:
        raise HTTPException(404, 'CLI device not found.')
    return {'revoked': True}


@router.post('/cli/auth/logout')
def cli_auth_logout(request: Request, user=Depends(require_user)):
    """Revoke the currently presented `cf_cli_...` token."""
    header = request.headers.get('authorization', '')
    _, _, token = header.partition(' ')
    try:
        revoked = cli_auth.revoke_raw_token(token, user['id'])
    except (SQLAlchemyError, RuntimeError) as error:
        raise _unavailable(error) from None
    return {'revoked': revoked}
