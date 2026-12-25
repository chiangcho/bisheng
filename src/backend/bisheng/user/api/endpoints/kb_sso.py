"""Knowledge-base SSO: a service-account ticket exchanged for a browser session.

``POST /api/v1/internal/kb-sso/ticket`` is called server-to-server by the host
platform with its service-account key; ``GET /api/v1/user/sso/consume`` is
called by the browser inside the embedding iframe. The ticket is a short-lived,
single-use Redis record, so the browser never sees the service credential.
"""

import hashlib
import secrets

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from loguru import logger

from bisheng.common.errcode.platform_auth import PlatformAuthError
from bisheng.common.request_scope import RequestScope, request_scope
from bisheng.common.schemas.api import resp_200
from bisheng.core.cache.redis_manager import get_redis_client
from bisheng.core.cache.serialization import RedisSerializationError, decode_redis_value
from bisheng.open_api.domain.services.credential_validator import validate_bearer
from bisheng.user.domain.services.platform_origin import public_origin
from bisheng.user.domain.services.platform_transport import deliver, selected_sid
from bisheng.user.platform_auth_runtime import platform_auth_service

router = APIRouter(tags=["Knowledge base SSO"])

TICKET_KEY = "kb_sso:ticket:{}"


def kb_sso_settings():
    from bisheng.common.services.config_service import settings

    return settings.kb_sso


def _ticket_key(ticket: str) -> str:
    return TICKET_KEY.format(hashlib.sha256(ticket.encode("utf-8")).hexdigest())


@router.post("/internal/kb-sso/ticket")
@request_scope(RequestScope.CREDENTIAL)
async def issue_ticket(request: Request):
    """Mint a single-use ticket for the caller's resource owner."""
    principal = await validate_bearer(request.headers.get("authorization"))
    if not principal.resource_owner_user_id:
        # Without an owning person the session could only act as the account
        # shell, and every knowledge action would fail downstream.
        raise PlatformAuthError("invalid_auth_request")

    conf = kb_sso_settings()
    ticket = secrets.token_urlsafe(32)
    redis = await get_redis_client()
    await redis.aset(
        _ticket_key(ticket),
        {"user_id": principal.resource_owner_user_id, "tenant_id": principal.tenant_id},
        expiration=int(conf.ticket_ttl_seconds),
    )
    return resp_200(
        {
            "ticket": ticket,
            "consume_path": conf.consume_path,
            "expires_in": int(conf.ticket_ttl_seconds),
        }
    )


@router.get("/user/sso/consume")
@request_scope(RequestScope.PUBLIC)
async def consume_ticket(request: Request, ticket: str = ""):
    """Redeem a ticket and land on the embedded knowledge page with cookies set."""
    payload = await _consume(ticket)
    if payload is None:
        # A stale, reused or forged ticket must not bounce to the login page:
        # inside an iframe that would look like an unrelated SSO failure.
        raise PlatformAuthError("invalid_access_token")

    user_id, tenant_id = int(payload["user_id"]), int(payload["tenant_id"])
    auth = platform_auth_service()
    response = RedirectResponse(kb_sso_settings().redirect_path, status_code=303)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    sid = selected_sid(request)
    token = request.cookies.get(f"platform_access_{sid}") if sid else None
    if token:
        try:
            current = await auth.inspect(token)
        except PlatformAuthError as exc:
            if exc.reason == "auth_service_unavailable":
                raise
        else:
            if (
                current["session_id"] == sid
                and current["refresh_mode"] == "cookie"
                and int(current["user"]["id"]) == user_id
                and int(current["tenant"]["id"]) == tenant_id
            ):
                return response

    data = await auth.issue(user_id, tenant_id, "bisheng-web")
    deliver(response, request, data)
    # The selector only names the session; auth still verifies the access cookie.
    response.set_cookie(
        "platform_session_hint",
        data["session_id"],
        max_age=data["expires_in"],
        path="/",
        secure=public_origin(request).startswith("https://"),
        httponly=False,
        samesite="lax",
    )
    return response


async def _consume(ticket: str):
    """Atomically remove the ticket; ``None`` when it is absent or unreadable."""
    if not ticket:
        return None
    key = _ticket_key(ticket)
    try:
        redis = await get_redis_client()
        await redis.acluster_nodes(key)
        raw = await redis.async_connection.getdel(key)
        if raw is None:
            return None
        payload = decode_redis_value(key, raw)
    except RedisSerializationError:
        return None
    except Exception:
        logger.opt(exception=True).warning("kb_sso ticket redemption failed")
        return None
    if not isinstance(payload, dict) or not payload.get("user_id") or not payload.get("tenant_id"):
        return None
    return payload
