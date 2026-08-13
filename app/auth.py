import logging
from typing import Any

import requests

from app.config import Settings

logger = logging.getLogger(__name__)


class AuthError(RuntimeError):
    pass


def fetch_access_token(settings: Settings, session: requests.Session) -> str:
    payload = {
        "userName": settings.username,
        "password": settings.password,
        "profileName": settings.profile_name,
    }

    logger.info("Authenticating against %s", settings.login_url)
    response = session.post(
        settings.login_url,
        json=payload,
        timeout=settings.request_timeout_seconds,
    )

    if response.status_code != 200:
        raise AuthError(
            f"Login failed with HTTP {response.status_code}: {response.text[:500]}"
        )

    try:
        body: dict[str, Any] = response.json()
    except ValueError as exc:
        raise AuthError("Login response was not valid JSON") from exc

    token = body.get("accessToken")
    if not token:
        raise AuthError(
            f"Login response missing accessToken. status={body.get('status')}"
        )

    logger.info("Authentication successful")
    return token
