"""Public endpoints used by tracked websites: the SDK file and event collection.

These are the ONLY routes with open CORS (any origin may call them). They never use
cookies, so a malicious site can't act as a logged-in zLens user through them.
"""
import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, Response
from pydantic import ValidationError

from app.config import SDK_PATH
from app.deps import DbSession
from app.schemas.collect import CollectPayload
from app.services.enrichment import is_bot
from app.services.ingest import collect_rate_limiter, ingest_events, site_cache

router = APIRouter(tags=["collect"])
log = logging.getLogger("zlens.collect")

MAX_BODY_BYTES = 16 * 1024
_CORS = {"Access-Control-Allow-Origin": "*"}


def _reply(status: int, detail: str | None = None) -> Response:
    if detail is None:
        return Response(status_code=status, headers=_CORS)
    return Response(
        content=json.dumps({"detail": detail}),
        status_code=status,
        media_type="application/json",
        headers=_CORS,
    )


def client_ip(request: Request) -> str | None:
    """Best guess of the visitor's real IP behind Render's proxy (used for country + rate limit).

    1. CF-Connecting-IP / True-Client-IP: set by Cloudflare (in front of Render); a
       visitor cannot forge them because Cloudflare overwrites any value they send.
    2. X-Forwarded-For: first entry. Can be spoofed, so it is only the fallback.
    3. The direct TCP peer (local development).
    """
    for header in ("cf-connecting-ip", "true-client-ip"):
        value = request.headers.get(header)
        if value:
            return value.strip()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.client.host if request.client else None


async def read_limited_body(request: Request) -> bytes | None:
    """Read the body, but give up (None) if it is larger than MAX_BODY_BYTES."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        return None
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            return None
    return body


@router.options("/api/collect", include_in_schema=False)
def collect_preflight() -> Response:
    # The SDK sends text/plain (no preflight needed), but answer politely if a client asks.
    return Response(
        status_code=204,
        headers={
            **_CORS,
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "86400",
        },
    )


@router.post("/api/collect", status_code=204)
def collect(
    request: Request,
    db: DbSession,
    body: bytes | None = Depends(read_limited_body),
) -> Response:
    if body is None:
        return _reply(413, "Payload too large")

    ip = client_ip(request)
    if not collect_rate_limiter.allow(ip or "unknown"):
        return _reply(429, "Too many requests")

    # Body is sent as text/plain to avoid a CORS preflight; parse the JSON ourselves.
    try:
        payload = CollectPayload.model_validate(json.loads(body))
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError):
        return _reply(400, "Invalid payload")

    user_agent = request.headers.get("user-agent")
    if is_bot(user_agent):
        return _reply(204)  # silently ignore crawlers / automation

    site = site_cache.get(db, payload.tracking_id)
    if site is None:
        return _reply(404, "Unknown tracking id")
    if site.is_demo:
        return _reply(403, "Demo site does not accept live events")

    try:
        ingest_events(db, site, payload, user_agent=user_agent, ip=ip)
    except Exception:
        db.rollback()
        log.exception("Failed to store events")
        return _reply(503, "Temporarily unavailable")  # SDK keeps them for a retry
    return _reply(204)


@router.get("/zlens.js", include_in_schema=False)
def tracking_script() -> Response:
    if not SDK_PATH.is_file():
        return _reply(404, "SDK not found")
    return FileResponse(
        SDK_PATH,
        media_type="application/javascript",
        headers={**_CORS, "Cache-Control": "public, max-age=300"},
    )
