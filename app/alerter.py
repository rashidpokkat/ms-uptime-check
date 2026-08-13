from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

import requests

from app.alert_logic import AlertItem, AlertPlan
from app.config import Settings

logger = logging.getLogger(__name__)


def _fmt_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _failure_reason(item: AlertItem) -> str:
    result = item.result
    bits: list[str] = []
    if result.http_status is not None:
        bits.append(f"HTTP {result.http_status}")
    if result.body_status:
        bits.append(f"status={result.body_status}")
    if result.error:
        bits.append(result.error)
    return " · ".join(bits) if bits else "Liveness check failed"


def _service_widgets(items: list[AlertItem], *, include_duration: bool) -> list[dict]:
    widgets: list[dict] = []
    for item in items:
        widgets.append(
            {
                "decoratedText": {
                    "topLabel": "Service",
                    "text": f"<b>{item.result.service}</b>",
                    "bottomLabel": item.result.url,
                    "wrapText": True,
                }
            }
        )
        widgets.append(
            {
                "decoratedText": {
                    "topLabel": "Reason",
                    "text": _failure_reason(item),
                    "wrapText": True,
                }
            }
        )
        if include_duration:
            duration_text = (
                "Just detected"
                if item.duration_seconds < 1
                else item.duration_label
            )
            widgets.append(
                {
                    "decoratedText": {
                        "topLabel": "Down since",
                        "text": _fmt_time(item.first_failure_at),
                        "bottomLabel": f"Failure duration: {duration_text}",
                        "wrapText": True,
                    }
                }
            )
        widgets.append({"divider": {}})

    if widgets and "divider" in widgets[-1]:
        widgets.pop()
    return widgets


def _resolved_widgets(items: list[AlertItem]) -> list[dict]:
    widgets: list[dict] = []
    for item in items:
        widgets.append(
            {
                "decoratedText": {
                    "topLabel": "Service",
                    "text": f"<b>{item.result.service}</b>",
                    "bottomLabel": item.result.url,
                    "wrapText": True,
                }
            }
        )
        widgets.append(
            {
                "decoratedText": {
                    "topLabel": "Outage window",
                    "text": (
                        f"{_fmt_time(item.first_failure_at)} → {_fmt_time(datetime.now(timezone.utc))}"
                    ),
                    "bottomLabel": f"Total downtime: {item.duration_label}",
                    "wrapText": True,
                }
            }
        )
        widgets.append({"divider": {}})

    if widgets and "divider" in widgets[-1]:
        widgets.pop()
    return widgets


def build_failure_card(items: list[AlertItem], *, ongoing: bool, base_url: str) -> dict:
    count = len(items)
    if ongoing:
        title = "🔴 Still Down"
        subtitle = f"{count} microservice(s) still failing after cooldown"
    else:
        title = "🔴 Microservice Down"
        subtitle = f"{count} microservice(s) failed liveness check"

    return {
        "cardsV2": [
            {
                "cardId": f"ms-uptime-failure-{uuid.uuid4().hex[:12]}",
                "card": {
                    "header": {
                        "title": title,
                        "subtitle": subtitle,
                    },
                    "sections": [
                        {
                            "header": "Environment",
                            "widgets": [
                                {
                                    "decoratedText": {
                                        "topLabel": "Base URL",
                                        "text": base_url,
                                    }
                                },
                                {
                                    "decoratedText": {
                                        "topLabel": "Checked at",
                                        "text": _fmt_time(datetime.now(timezone.utc)),
                                    }
                                },
                            ],
                        },
                        {
                            "header": "Failed services",
                            "collapsible": count > 3,
                            "uncollapsibleWidgetsCount": 6,
                            "widgets": _service_widgets(items, include_duration=True),
                        },
                    ],
                },
            }
        ]
    }


def build_resolve_card(items: list[AlertItem], base_url: str) -> dict:
    count = len(items)
    return {
        "cardsV2": [
            {
                "cardId": f"ms-uptime-resolved-{uuid.uuid4().hex[:12]}",
                "card": {
                    "header": {
                        "title": "🟢 Microservice Recovered",
                        "subtitle": f"{count} microservice(s) are healthy again",
                    },
                    "sections": [
                        {
                            "header": "Environment",
                            "widgets": [
                                {
                                    "decoratedText": {
                                        "topLabel": "Base URL",
                                        "text": base_url,
                                    }
                                },
                                {
                                    "decoratedText": {
                                        "topLabel": "Resolved at",
                                        "text": _fmt_time(datetime.now(timezone.utc)),
                                    }
                                },
                            ],
                        },
                        {
                            "header": "Recovered services",
                            "collapsible": count > 3,
                            "uncollapsibleWidgetsCount": 4,
                            "widgets": _resolved_widgets(items),
                        },
                    ],
                },
            }
        ]
    }


def _post_card(
    settings: Settings,
    session: requests.Session,
    payload: dict,
    label: str,
) -> None:
    response = session.post(
        settings.google_chat_webhook_url,
        json=payload,
        timeout=settings.request_timeout_seconds,
    )
    if not response.ok:
        logger.error(
            "Google Chat %s failed: HTTP %s %s",
            label,
            response.status_code,
            response.text[:500],
        )
        response.raise_for_status()
    logger.info("Google Chat %s sent successfully", label)


def send_planned_alerts(
    settings: Settings,
    session: requests.Session,
    plan: AlertPlan,
) -> None:
    if not plan.has_messages:
        logger.info("No alert messages to send (all healthy or still in cooldown)")
        return

    if plan.new_failures:
        logger.warning("Sending NEW failure alert for %d service(s)", len(plan.new_failures))
        _post_card(
            settings,
            session,
            build_failure_card(plan.new_failures, ongoing=False, base_url=settings.base_url),
            "new-failure alert",
        )

    if plan.ongoing_failures:
        logger.warning(
            "Sending ONGOING failure alert for %d service(s)",
            len(plan.ongoing_failures),
        )
        _post_card(
            settings,
            session,
            build_failure_card(plan.ongoing_failures, ongoing=True, base_url=settings.base_url),
            "ongoing-failure alert",
        )

    if plan.resolved:
        logger.info("Sending RESOLVED alert for %d service(s)", len(plan.resolved))
        _post_card(
            settings,
            session,
            build_resolve_card(plan.resolved, settings.base_url),
            "resolve alert",
        )
