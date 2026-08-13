from __future__ import annotations

import logging
import sys
from datetime import timedelta

import requests

from app.alert_logic import decide_alerts
from app.alerter import send_planned_alerts
from app.auth import AuthError, fetch_access_token
from app.checker import CheckResult, check_all_services
from app.config import Settings
from app.state import AlertStateStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger("ms-uptime")


def _process_results(settings: Settings, session: requests.Session, results: list[CheckResult]) -> int:
    store = AlertStateStore(settings.state_file_path)
    store.load()

    plan = decide_alerts(
        results=results,
        store=store,
        cooldown=timedelta(hours=settings.alert_cooldown_hours),
    )

    if plan.suppressed:
        logger.info(
            "Suppressed repeat alerts (within %.1fh cooldown): %s",
            settings.alert_cooldown_hours,
            ", ".join(plan.suppressed),
        )

    try:
        send_planned_alerts(settings, session, plan)
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to send Google Chat alert(s): %s", exc)
        # Still persist state so we do not spam on retry storms after partial sends.
        store.save()
        return 1

    store.save()

    failures = [r for r in results if not r.ok]
    return 1 if failures else 0


def run() -> int:
    settings = Settings.from_env()
    settings.validate()

    session = requests.Session()
    session.headers.update({"Accept": "application/json"})

    try:
        access_token = fetch_access_token(settings, session)
    except AuthError as exc:
        logger.error("Authentication failed: %s", exc)
        failure = CheckResult(
            service="auth-login",
            url=settings.login_url,
            ok=False,
            http_status=None,
            body_status=None,
            error=str(exc),
        )
        return _process_results(settings, session, [failure])

    results = check_all_services(settings, session, access_token)

    for result in results:
        if result.ok:
            logger.info(result.summary())
        else:
            logger.error(result.summary())

    failures = [r for r in results if not r.ok]
    logger.info(
        "Check complete: %d/%d healthy",
        len(results) - len(failures),
        len(results),
    )

    return _process_results(settings, session, results)


if __name__ == "__main__":
    sys.exit(run())
