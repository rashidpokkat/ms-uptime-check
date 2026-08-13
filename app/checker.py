from dataclasses import dataclass
from typing import Any

import requests

from app.config import Settings


@dataclass
class CheckResult:
    service: str
    url: str
    ok: bool
    http_status: int | None
    body_status: str | None
    error: str | None = None

    def summary(self) -> str:
        if self.ok:
            return f"{self.service}: UP"
        parts = [f"{self.service}: DOWN"]
        if self.http_status is not None:
            parts.append(f"http={self.http_status}")
        if self.body_status:
            parts.append(f"status={self.body_status}")
        if self.error:
            parts.append(self.error)
        return " | ".join(parts)


def check_service(
    settings: Settings,
    session: requests.Session,
    service: str,
    access_token: str,
) -> CheckResult:
    url = settings.liveness_url(service)
    headers = {"Authorization": f"Bearer {access_token}"}

    try:
        response = session.get(
            url,
            headers=headers,
            timeout=settings.request_timeout_seconds,
        )
    except requests.RequestException as exc:
        return CheckResult(
            service=service,
            url=url,
            ok=False,
            http_status=None,
            body_status=None,
            error=str(exc),
        )

    body_status: str | None = None
    try:
        body: dict[str, Any] = response.json()
        body_status = str(body.get("status")) if body.get("status") is not None else None
    except ValueError:
        body_status = None

    ok = response.status_code == 200 and body_status == "UP"
    error = None
    if not ok:
        if response.status_code != 200:
            error = f"unexpected HTTP status"
        elif body_status != "UP":
            error = f"liveness body status is {body_status!r}, expected 'UP'"

    return CheckResult(
        service=service,
        url=url,
        ok=ok,
        http_status=response.status_code,
        body_status=body_status,
        error=error,
    )


def check_all_services(
    settings: Settings,
    session: requests.Session,
    access_token: str,
) -> list[CheckResult]:
    return [
        check_service(settings, session, service, access_token)
        for service in settings.services
    ]
