"""Authentication and database dependencies for API endpoints."""

import asyncio
import time
from typing import Any, Dict, Optional, Tuple
from fastapi import Cookie, Depends, Header, HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.mongodb import ObjectId, get_db, get_db_epoch

settings = get_settings()

# Short-TTL in-process user cache avoids redundant MongoDB roundtrips on every authenticated API call
_USER_CACHE: Dict[str, Tuple[int, float, Dict[str, Any]]] = {}
_USER_CACHE_TTL_SEC = 60.0


def invalidate_user_cache(user_id: Optional[str] = None) -> None:
    """Clear cached user record after profile, password, or settings mutations."""
    if user_id is None:
        _USER_CACHE.clear()
    else:
        _USER_CACHE.pop(str(user_id), None)


async def _extract_token_from_request(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    cookie_token: Optional[str] = Cookie(default=None, alias=settings.AUTH_COOKIE_NAME),
) -> Optional[str]:
    """Extract JWT token from Authorization header or HttpOnly session cookie."""
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    if cookie_token:
        return cookie_token.strip()
    # Also check raw request cookies in case alias mapping differs
    raw_cookie = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if raw_cookie:
        return raw_cookie.strip()
    return None


async def get_optional_current_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    cookie_token: Optional[str] = Cookie(default=None, alias=settings.AUTH_COOKIE_NAME),
) -> Optional[Dict[str, Any]]:
    """Retrieve current authenticated user if token is valid, otherwise return None.

    Does not raise 401, allowing guest workflows to proceed uninterrupted.
    """
    token = await _extract_token_from_request(request, authorization, cookie_token)
    if not token:
        return None

    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        return None

    db = get_db()
    if db is None:
        return None

    user_id = str(payload["sub"])
    now_mono = time.monotonic()
    db_epoch = get_db_epoch()
    cached = _USER_CACHE.get(user_id)
    if cached and cached[0] == db_epoch and (now_mono - cached[1]) < _USER_CACHE_TTL_SEC:
        u_doc = cached[2]
        if u_doc.get("is_active", True):
            return u_doc
        return None

    try:
        id_candidates: list[Any] = [user_id]
        if ObjectId.is_valid(user_id):
            id_candidates.append(ObjectId(user_id))
        user = await asyncio.wait_for(
            db.users.find_one({"_id": {"$in": id_candidates}}),
            timeout=6.0,
        )
        if not user or not user.get("is_active", True):
            _USER_CACHE.pop(user_id, None)
            return None
        _USER_CACHE[user_id] = (db_epoch, now_mono, user)
        if len(_USER_CACHE) > 2000:
            _USER_CACHE.clear()
        return user
    except Exception:
        return None


async def get_current_user(
    optional_user: Optional[Dict[str, Any]] = Depends(get_optional_current_user),
) -> Dict[str, Any]:
    """Enforce authentication requirement on protected endpoints.

    Raises HTTP 401 if token is missing, expired, or invalid.
    """
    if optional_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in to access this resource.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return optional_user
