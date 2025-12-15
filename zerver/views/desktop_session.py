import logging
from typing import Annotated, Any

from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.utils.translation import gettext as _

from corporate.lib.desktop_auth import (
    generate_desktop_session_token,
    validate_desktop_session,
    consume_desktop_session,
)
from zerver.decorator import zulip_login_required
from zerver.lib.exceptions import JsonableError
from zerver.lib.response import json_error, json_success
from zerver.lib.typed_endpoint import typed_endpoint

desktop_session_logger = logging.getLogger("zerver.views.desktop_session")


@typed_endpoint
@zulip_login_required
def generate_desktop_session_token_view(request: HttpRequest) -> HttpResponse:
    """
    Generate a desktop session token for the authenticated user.

    This endpoint allows the desktop app to generate a secure token that can be used
    to authenticate the user for billing page access without requiring a full login session.

    Returns:
        JSON response with desktop_session_token if successful
        JSON error response if user lacks billing access
    """
    user = request.user
    assert user.is_authenticated

    # Check if user has billing access
    if not user.has_billing_access:
        desktop_session_logger.warning(
            "User %s attempted to generate desktop session token without billing access",
            user.email,
        )
        return json_error(
            request,
            msg=_("You do not have permission to access billing features."),
            data={"result": "error", "code": "no_billing_access"},
        )

    try:
        # Generate desktop session token
        token = generate_desktop_session_token(user)

        desktop_session_logger.info(
            "Generated desktop session token for user %s (realm %s)",
            user.email,
            user.realm.string_id,
        )

        return json_success(
            request,
            data={
                "result": "success",
                "desktop_session_token": token,
                "expires_in_seconds": 300,  # 5 minutes
            },
        )

    except Exception as e:
        desktop_session_logger.error(
            "Error generating desktop session token for user %s: %s",
            user.email,
            str(e),
        )
        return json_error(
            request,
            msg=_("Failed to generate desktop session token."),
        )


@typed_endpoint
def validate_desktop_session_view(
    request: HttpRequest,
    *,
    desktop_session_token: Annotated[str, "desktop_session_token"],
) -> HttpResponse:
    """
    Validate a desktop session token.

    This endpoint validates a desktop session token and returns session information
    if the token is valid. The token is not consumed by this endpoint.

    Parameters:
        desktop_session_token: The token to validate

    Returns:
        JSON response with session data if token is valid
        JSON error response if token is invalid or expired
    """
    try:
        session_data = validate_desktop_session(desktop_session_token)

        if session_data is None:
            return json_error(
                request,
                msg=_("Invalid or expired desktop session token."),
                data={"result": "error", "code": "invalid_token"},
            )

        desktop_session_logger.info(
            "Validated desktop session token for user %s (realm %s)",
            session_data.get("email"),
            session_data.get("realm_id"),
        )

        return json_success(
            request,
            data={
                "result": "success",
                "session_data": {
                    "user_id": session_data.get("user_id"),
                    "realm_id": session_data.get("realm_id"),
                    "email": session_data.get("email"),
                },
            },
        )

    except Exception as e:
        desktop_session_logger.error(
            "Error validating desktop session token: %s",
            str(e),
        )
        return json_error(
            request,
            msg=_("Failed to validate desktop session token."),
        )


@typed_endpoint
def consume_desktop_session_view(
    request: HttpRequest,
    *,
    desktop_session_token: Annotated[str, "desktop_session_token"],
) -> HttpResponse:
    """
    Consume a desktop session token (single-use).

    This endpoint validates and consumes a desktop session token, ensuring it can only
    be used once. This should be used when actually accessing the billing page.

    Parameters:
        desktop_session_token: The token to consume

    Returns:
        JSON response with session data if token was valid and consumed
        JSON error response if token is invalid, expired, or already used
    """
    try:
        session_data = consume_desktop_session(desktop_session_token)

        if session_data is None:
            return json_error(
                request,
                msg=_("Invalid, expired, or already used desktop session token."),
                data={"result": "error", "code": "invalid_token"},
            )

        desktop_session_logger.info(
            "Consumed desktop session token for user %s (realm %s)",
            session_data.get("email"),
            session_data.get("realm_id"),
        )

        return json_success(
            request,
            data={
                "result": "success",
                "session_data": {
                    "user_id": session_data.get("user_id"),
                    "realm_id": session_data.get("realm_id"),
                    "email": session_data.get("email"),
                },
            },
        )

    except Exception as e:
        desktop_session_logger.error(
            "Error consuming desktop session token: %s",
            str(e),
        )
        return json_error(
            request,
            msg=_("Failed to consume desktop session token."),
        )


def desktop_session_error_page(request: HttpRequest) -> HttpResponse:
    """
    Render error page for desktop session authentication failures.

    This page is shown when desktop session token validation fails during
    billing page access.
    """
    error_code = request.GET.get("error", "invalid_token")
    error_messages = {
        "invalid_token": _("The desktop session link you used is invalid or has expired."),
        "no_billing_access": _("You do not have permission to access billing features."),
        "session_expired": _("Your desktop session has expired. Please try again."),
        "server_error": _("A server error occurred. Please try again later."),
    }

    error_message = error_messages.get(error_code, _("An unknown error occurred."))

    context = {
        "error_code": error_code,
        "error_message": error_message,
        "show_retry_button": error_code in ["invalid_token", "session_expired", "server_error"],
    }

    from django.shortcuts import render
    return render(request, "corporate/billing/desktop_session_error.html", context)