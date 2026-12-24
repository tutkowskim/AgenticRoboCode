"""Load per-bot configuration and resolve credentials outside provider adapters."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from .paths import BOT_ROOT, ROOT


@dataclass(frozen=True)
class BotSettings:
    name: str
    provider_url: str
    api_key: str = field(repr=False)
    model: str
    route: str = ""
    timeout: float = 30
    artifact_root: Path = ROOT / "artifacts"
    max_tokens: int = 3000

    def routing_body(self) -> dict | None:
        """Routing is an agent request setting, independent of the provider adapter."""
        if urlparse(self.provider_url).hostname != "openrouter.ai":
            return None
        routing = {"allow_fallbacks": False, "require_parameters": True}
        if self.route:
            routing["only"] = [self.route]
        return {"provider": routing}


def load_env(path: Path) -> None:
    """Load literal KEY=value entries; existing environment variables win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def profiles() -> dict[str, dict]:
    """Discover bots from their own agent.json files, without a central registry."""
    return {
        path.parent.name: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(BOT_ROOT.glob("*/agent.json"))
    }


def load_settings(name: str) -> BotSettings:
    profile = profiles()[name]
    prefix = "BOT_" + name.upper() + "_"

    def value(key: str, global_key: str, default: str = "") -> str:
        return os.getenv(prefix + key, os.getenv(global_key, default))

    # Resolve scope before spelling: both per-bot spellings beat global settings.
    provider_url = next(
        (
            os.environ[key]
            for key in (
                prefix + "PROVIDER_URL",
                prefix + "BASE_URL",
                "LLM_PROVIDER_URL",
                "LLM_BASE_URL",
            )
            if key in os.environ
        ),
        profile["provider_url"],
    )
    key_env = value("API_KEY_ENV", "LLM_API_KEY_ENV", profile["api_key_env"])
    return BotSettings(
        name=name,
        provider_url=provider_url,
        api_key=os.getenv(key_env, ""),
        model=value("MODEL", "LLM_MODEL", profile["model"]),
        route=value("ROUTE", "OPENROUTER_ROUTE", profile.get("route", "")),
        timeout=float(value("TIMEOUT", "LLM_TIMEOUT", str(profile.get("timeout", 30)))),
        artifact_root=Path(os.getenv("LLM_ARTIFACT_DIR", str(ROOT / "artifacts"))),
        max_tokens=int(
            value("MAX_TOKENS", "LLM_MAX_TOKENS", str(profile.get("max_tokens", 3000)))
        ),
    )


def model_source(settings: BotSettings):
    from .providers import ModelProvider

    if not settings.api_key.strip():
        raise ValueError(
            f"{settings.name}: provider API key is missing; set its configured "
            "credential environment variable or add it to .env"
        )
    return ModelProvider(settings.provider_url, settings.api_key, settings.model)
