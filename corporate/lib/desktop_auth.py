import secrets
import logging
from datetime import timedelta
from typing import Optional

from django.conf import settings
from django.core.cache import cache
from django.utils.timezone import now as timezone_now

from zerver.models import UserProfile
from zerver.lib.sessions import SessionEngine

desktop_auth_logger = logging.getLogger("corporate.desktop_auth")


DESKTOP_SESSION_TOKEN_EXPIRY_SECONDS = 300  # 5 minutes
DESKTOP_SESSION_CACHE_PREFIX = "desktop_session_token"


def generate_desktop_session_token(user_profile: UserProfile) -> str:
    """
    Generate a secure session token for desktop app billing access.

    This token can be used to authenticate the user for billing page access
    from the desktop app without requiring a full login session.

    Args:
        user_profile: The user requesting billing access

    Returns:
        str: A secure token that can be used for desktop session authentication
    """
    token = secrets.token_urlsafe(32)
    expiry_time = timezone_now() + timedelta(seconds=DESKTOP_SESSION_TOKEN_EXPIRY_SECONDS)

    cache_key = f"{DESKTOP_SESSION_CACHE_PREFIX}:{token}"
    cache_data = {
        "user_id": user_profile.id,
        "realm_id": user_profile.realm_id,
        "email": user_profile.email,
        "created_at": timezone_now().isoformat(),
        "expires_at": expiry_time.isoformat(),
    }

    # Store in cache with expiry
    cache.set(cache_key, cache_data, DESKTOP_SESSION_TOKEN_EXPIRY_SECONDS)

    desktop_auth_logger.info(
        "Generated desktop session token for user %s (realm %s)",
        user_profile.id,
        user_profile.realm_id,
    )

    return token


def validate_desktop_session(token: str) -> Optional[dict]:
    """
    Validate a desktop session token and return session data if valid.

    Args:
        token: The desktop session token to validate

    Returns:
        dict | None: Session data if token is valid, None otherwise
    """
    if not token:
        return None

    cache_key = f"{DESKTOP_SESSION_CACHE_PREFIX}:{token}"
    session_data = cache.get(cache_key)

    if not session_data:
        desktop_auth_logger.warning("Invalid or expired desktop session token: %s", token[:8] + "...")
        return None

    # Check if token has expired
    expires_at = session_data.get("expires_at")
    if expires_at:
        from datetime import datetime
        expiry_time = datetime.fromisoformat(expires_at)
        if timezone_now() > expiry_time:
            cache.delete(cache_key)
            desktop_auth_logger.warning("Desktop session token expired: %s", token[:8] + "...")
            return None

    desktop_auth_logger.info(
        "Validated desktop session token for user %s (realm %s)",
        session_data.get("user_id"),
        session_data.get("realm_id"),
    )

    return session_data


def consume_desktop_session(token: str) -> Optional[dict]:
    """
    Validate and consume a desktop session token (single-use).

    This function validates the token and immediately removes it from cache
    to ensure it can only be used once.

    Args:
        token: The desktop session token to consume

    Returns:
        dict | None: Session data if token was valid and consumed, None otherwise
    """
    session_data = validate_desktop_session(token)

    if session_data:
        # Remove the token from cache to ensure single use
        cache_key = f"{DESKTOP_SESSION_CACHE_PREFIX}:{token}"
        cache.delete(cache_key)

        desktop_auth_logger.info(
            "Consumed desktop session token for user %s (realm %s)",
            session_data.get("user_id"),
            session_data.get("realm_id"),
        )

    return session_data


def is_desktop_session_request(request) -> bool:
    """
    Check if the request is coming from a desktop session.

    Args:
        request: The Django request object

    Returns:
        bool: True if this is a desktop session request
    """
    # Check for desktop session token in query parameters
    desktop_token = request.GET.get('desktop_session_token')
    if desktop_token:
        return True

    # Check for desktop session cookie
    desktop_cookie = request.COOKIES.get('desktop_session')
    if desktop_cookie:
        return True

    # Check for custom header that desktop app might send
    desktop_header = request.headers.get('X-Desktop-App')
    if desktop_header == 'true':
        return True

    return False


def set_desktop_session_cookie(response, session_data: dict) -> None:
    """
    Set a temporary cookie to indicate desktop session context.

    Args:
        response: The Django response object
        session_data: Session data to store in cookie
    """
    import json

    cookie_value = json.dumps({
        "user_id": session_data.get("user_id"),
        "realm_id": session_data.get("realm_id"),
        "desktop_session": True,
    })

    response.set_cookie(
        'desktop_session',
        cookie_value,
        max_age=DESKTOP_SESSION_TOKEN_EXPIRY_SECONDS,
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite=settings.SESSION_COOKIE_SAMESITE,
    )


def clear_desktop_session_cookie(response) -> None:
    """
    Clear the desktop session cookie.

    Args:
        response: The Django response object
    """
    response.delete_cookie('desktop_session')