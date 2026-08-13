from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.checker import CheckResult
from app.state import AlertStateStore, ServiceFailureState, format_duration, utc_now


@dataclass
class AlertItem:
    kind: str  # new_failure | ongoing_failure | resolved
    result: CheckResult
    first_failure_at: datetime
    duration_seconds: float
    last_alert_at: datetime | None = None

    @property
    def duration_label(self) -> str:
        return format_duration(self.duration_seconds)


@dataclass
class AlertPlan:
    new_failures: list[AlertItem]
    ongoing_failures: list[AlertItem]
    resolved: list[AlertItem]
    suppressed: list[str]

    @property
    def has_messages(self) -> bool:
        return bool(self.new_failures or self.ongoing_failures or self.resolved)


def decide_alerts(
    results: list[CheckResult],
    store: AlertStateStore,
    cooldown: timedelta,
    now: datetime | None = None,
) -> AlertPlan:
    """Decide which alerts to send and mutate in-memory store accordingly.

    Rules:
    - All healthy → no alerts
    - First failure → send failure alert, start tracking
    - Still failing within cooldown → suppress
    - Still failing after cooldown → send ongoing failure with total downtime
    - Recovers while tracked → send resolve alert with total downtime, clear state
    """
    now = now or utc_now()
    new_failures: list[AlertItem] = []
    ongoing_failures: list[AlertItem] = []
    resolved: list[AlertItem] = []
    suppressed: list[str] = []

    result_by_service = {r.service: r for r in results}
    previously_down = set(store.services.keys())
    currently_up = {r.service for r in results if r.ok}

    for service in sorted(previously_down & currently_up):
        prior = store.services[service]
        result = result_by_service[service]
        duration = (now - prior.first_failure_at).total_seconds()
        resolved.append(
            AlertItem(
                kind="resolved",
                result=result,
                first_failure_at=prior.first_failure_at,
                duration_seconds=duration,
                last_alert_at=prior.last_alert_at,
            )
        )
        del store.services[service]

    for result in results:
        if result.ok:
            continue

        prior = store.services.get(result.service)
        if prior is None:
            store.services[result.service] = ServiceFailureState(
                first_failure_at=now,
                last_alert_at=now,
                last_error=result.error,
                last_http_status=result.http_status,
                url=result.url,
            )
            new_failures.append(
                AlertItem(
                    kind="new_failure",
                    result=result,
                    first_failure_at=now,
                    duration_seconds=0,
                    last_alert_at=now,
                )
            )
            continue

        prior.last_error = result.error
        prior.last_http_status = result.http_status
        prior.url = result.url
        duration = (now - prior.first_failure_at).total_seconds()

        if now - prior.last_alert_at >= cooldown:
            prior.last_alert_at = now
            ongoing_failures.append(
                AlertItem(
                    kind="ongoing_failure",
                    result=result,
                    first_failure_at=prior.first_failure_at,
                    duration_seconds=duration,
                    last_alert_at=now,
                )
            )
        else:
            suppressed.append(result.service)

    return AlertPlan(
        new_failures=new_failures,
        ongoing_failures=ongoing_failures,
        resolved=resolved,
        suppressed=suppressed,
    )
