import os
from dataclasses import dataclass, field


def _csv_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


DEFAULT_SERVICES = [
    "appointment",
    "audit",
    "auth",
    "batch",
    "orders",
    "case",
    "cdr",
    "clinical-event",
    "communication",
    "config-server",
    "consent",
    "data-sync",
    "data-sync-cdr",
    "data-sync-mdm",
    "data-sync-patient",
    "epro",
    "event-config",
    "in-app-notification",
    "mdm-admin",
    "meeting",
    "messaging",
    "mongo-trigger",
    "notification",
    "patient",
    "payment",
    "reporting",
    "tag-management",
    "task-management",
    "tele-radiology",
    "template",
    "treatment-plan",
    "unified-search",
    "documents",
    "url-shortner",
    "webhook",
]


@dataclass
class Settings:
    base_url: str = "https://api.live.karkinos.in"
    login_path: str = "/auth/user/login"
    liveness_suffix: str = "/actuator/health/liveness"
    username: str = ""
    password: str = ""
    profile_name: str = "KDS"
    google_chat_webhook_url: str = ""
    request_timeout_seconds: int = 15
    alert_cooldown_hours: float = 4.0
    state_file_path: str = "/data/alert-state.json"
    services: list[str] = field(default_factory=lambda: list(DEFAULT_SERVICES))

    @classmethod
    def from_env(cls) -> "Settings":
        services_env = os.getenv("SERVICES", "").strip()
        services = _csv_list(services_env) if services_env else list(DEFAULT_SERVICES)

        return cls(
            base_url=os.getenv("BASE_URL", "https://api.live.karkinos.in").rstrip("/"),
            login_path=os.getenv("LOGIN_PATH", "/auth/user/login"),
            liveness_suffix=os.getenv(
                "LIVENESS_SUFFIX", "/actuator/health/liveness"
            ),
            username=os.getenv("AUTH_USERNAME", ""),
            password=os.getenv("AUTH_PASSWORD", ""),
            profile_name=os.getenv("AUTH_PROFILE_NAME", "KDS"),
            google_chat_webhook_url=os.getenv("GOOGLE_CHAT_WEBHOOK_URL", ""),
            request_timeout_seconds=int(os.getenv("REQUEST_TIMEOUT_SECONDS", "15")),
            alert_cooldown_hours=float(os.getenv("ALERT_COOLDOWN_HOURS", "4")),
            state_file_path=os.getenv("STATE_FILE_PATH", "/data/alert-state.json"),
            services=services,
        )

    def validate(self) -> None:
        missing = []
        if not self.username:
            missing.append("AUTH_USERNAME")
        if not self.password:
            missing.append("AUTH_PASSWORD")
        if not self.google_chat_webhook_url:
            missing.append("GOOGLE_CHAT_WEBHOOK_URL")
        if missing:
            raise ValueError(f"Missing required environment variables: {', '.join(missing)}")

    @property
    def login_url(self) -> str:
        return f"{self.base_url}{self.login_path}"

    def liveness_url(self, service: str) -> str:
        return f"{self.base_url}/{service}{self.liveness_suffix}"
