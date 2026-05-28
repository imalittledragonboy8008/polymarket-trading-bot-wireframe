"""Configuration loader for {{bot_name}}.

Layers, in order of precedence (later overrides earlier):
1. {{bot_name}}.toml                    (committed defaults)
2. {{bot_name}}.permissive.toml         (only if {{BOT_NAME_UPPER}}_PERMISSIVE=1)
3. Environment variables                 (.env loaded by uv/dotenv)

Returns a frozen Pydantic model so config is immutable at runtime.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class SafetyConfig(BaseModel, frozen=True):
    mode: Literal["OBSERVE", "QUOTE_ONLY", "ARMED", "LIVE"] = "OBSERVE"
    max_position: float = 0.0
    max_loss_per_day: float = 0.0
    killswitch_path: str = "/tmp/{{bot_name}}_KILL"


class TelegramConfig(BaseModel, frozen=True):
    enabled: bool = True
    bot_token: str = ""
    chat_id: str = ""


class PolymarketConfig(BaseModel, frozen=True):
    private_key: str = ""
    proxy_wallet: str = ""
    api_key: str = ""
    api_secret: str = ""
    api_passphrase: str = ""
    clob_base_url: str = "https://clob.polymarket.com"
    gamma_base_url: str = "https://gamma-api.polymarket.com"
    ws_enabled: bool = False
    polling_interval_s: int = 15


class HealthConfig(BaseModel, frozen=True):
    port: int = 8080
    threshold_s: int = 60


class SupervisorConfig(BaseModel, frozen=True):
    tick_interval_s: float = 1.0


class AppConfig(BaseModel, frozen=True):
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    polymarket: PolymarketConfig = Field(default_factory=PolymarketConfig)
    health: HealthConfig = Field(default_factory=HealthConfig)
    supervisor: SupervisorConfig = Field(default_factory=SupervisorConfig)
    # Bot-specific config sections appended here in archetype templates.


def _load_toml(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as f:
        return tomllib.load(f)


def _deep_merge(base: dict, overlay: dict) -> dict:
    result = dict(base)
    for k, v in overlay.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def _env_overrides() -> dict:
    """Pull recognised env vars into a config-shaped dict."""
    out: dict = {}
    if pk := os.environ.get("PRIVATE_KEY"):
        out.setdefault("polymarket", {})["private_key"] = pk
    if pw := os.environ.get("PROXY_WALLET"):
        out.setdefault("polymarket", {})["proxy_wallet"] = pw
    if tk := os.environ.get("TELEGRAM_BOT_TOKEN"):
        out.setdefault("telegram", {})["bot_token"] = tk
    if cid := os.environ.get("TELEGRAM_CHAT_ID"):
        out.setdefault("telegram", {})["chat_id"] = cid
    if hp := os.environ.get("{{BOT_NAME_UPPER}}_HEALTH_PORT"):
        out.setdefault("health", {})["port"] = int(hp)
    return out


def load_config(config_dir: Path | None = None) -> AppConfig:
    """Load layered config. Defaults to the directory containing the project root."""
    if config_dir is None:
        config_dir = Path.cwd()

    base = _load_toml(config_dir / "{{bot_name}}.toml")

    if os.environ.get("{{BOT_NAME_UPPER}}_PERMISSIVE") == "1":
        overlay = _load_toml(config_dir / "{{bot_name}}.permissive.toml")
        base = _deep_merge(base, overlay)

    base = _deep_merge(base, _env_overrides())
    return AppConfig(**base)
