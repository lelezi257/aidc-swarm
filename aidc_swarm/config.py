"""Site paths and host capacity, read at startup."""
from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class SiteSettings:
    data: Path
    identities: Path
    max_running: int
    max_chief: int
    max_per_employee: int

    @classmethod
    def load(cls) -> "SiteSettings":
        # The previous release stored all state under <data>/aidc.
        data = Path(os.getenv("AIDC_DATA_DIR") or os.getenv("JIUWENSWARM_DATA_DIR")
                    or Path.home() / ".aidc-swarm").expanduser().resolve()
        return cls(data, Path(os.getenv("AIDC_IDENTITIES_FILE") or data / "identities.json"),
                   int(os.getenv("AIDC_MAX_RUNNING", "4")), int(os.getenv("AIDC_MAX_CHIEF_RUNNING", os.getenv("AIDC_MAX_PER_EMPLOYEE","2"))), int(os.getenv("AIDC_MAX_PER_EMPLOYEE", "2")))


def deployment_path(name: str) -> Path | None:
    """Runtime configuration files can be replaced atomically without restarting the site."""
    names = {
        "domains": "AIDC_DOMAINS_FILE", "connectors": "AIDC_CONNECTORS_FILE",
        "catalog": "AIDC_PROVIDER_CATALOG_FILE", "ticket_routes": "AIDC_TICKET_ROUTES_FILE",
        "automatic_rules": "AIDC_AUTOMATIC_RULES_FILE", "notifications": "AIDC_NOTIFICATION_ROUTES_FILE",
        "channel_gateways": "AIDC_CHANNEL_GATEWAYS_FILE", "model_key": "AIDC_MASTER_KEY_FILE",
    }
    value = os.getenv(names[name])
    return Path(value) if value else None


def model_hosts() -> set[str]:
    return {host.strip().lower() for host in os.getenv("AIDC_MODEL_HOSTS","").split(",") if host.strip()}


def initial_model_name() -> str | None:
    return os.getenv("AIDC_MODEL") or None


def initial_models() -> list[dict]:
    model = initial_model_name()
    if not model:
        return []
    return [{"model_client_config": {"client_provider": os.getenv("AIDC_PROVIDER","OpenAI"),
             "model_name":model, "api_base":os.environ["AIDC_MODEL_URL"],
             "api_key":os.environ["AIDC_MODEL_KEY"].strip()}, "model_config_obj":{"model":model}}]
