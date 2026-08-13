from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)

    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


@dataclass
class ServiceFailureState:
    first_failure_at: datetime
    last_alert_at: datetime
    last_error: str | None = None
    last_http_status: int | None = None
    url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "first_failure_at": to_iso(self.first_failure_at),
            "last_alert_at": to_iso(self.last_alert_at),
            "last_error": self.last_error,
            "last_http_status": self.last_http_status,
            "url": self.url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ServiceFailureState":
        return cls(
            first_failure_at=parse_iso(data["first_failure_at"]),
            last_alert_at=parse_iso(data["last_alert_at"]),
            last_error=data.get("last_error"),
            last_http_status=data.get("last_http_status"),
            url=data.get("url"),
        )


class AlertStateStore:
    """Persistent failure state so CronJob runs can suppress / resolve alerts."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self.services: dict[str, ServiceFailureState] = {}

    def load(self) -> None:
        if not self.path.exists():
            logger.info("No alert state file at %s; starting fresh", self.path)
            self.services = {}
            return

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            services = raw.get("services", {})
            self.services = {
                name: ServiceFailureState.from_dict(payload)
                for name, payload in services.items()
            }
            logger.info("Loaded alert state for %d service(s)", len(self.services))
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            logger.warning("Corrupt alert state at %s (%s); starting fresh", self.path, exc)
            self.services = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": to_iso(utc_now()),
            "services": {name: state.to_dict() for name, state in self.services.items()},
        }
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.path)
        logger.info("Saved alert state for %d failing service(s)", len(self.services))
