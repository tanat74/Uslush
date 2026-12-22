"""Configuration module for the Telegram Transcription Bot.

Reads and validates environment variables at startup. Exits with a
descriptive error message if required variables are missing.
"""

import math
import os
import sys
from dataclasses import dataclass, field
from typing import NoReturn
from urllib.parse import urlsplit

VALID_BOT_MODES = frozenset({"polling", "webhook"})
VALID_ASR_PROVIDERS = frozenset({"gigaam", "openai", "wyoming"})


@dataclass
class Config:
    bot_token: str = field(repr=False)  # BOT_TOKEN (required); omitted from repr/logs
    bot_mode: str         # BOT_MODE: "polling" | "webhook" (default: "polling")
    webhook_url: str      # WEBHOOK_URL (required when bot_mode="webhook")
    webhook_port: int     # WEBHOOK_PORT (default: 8443)
    poll_interval: float  # POLL_INTERVAL seconds between getUpdates (default: 60)
    allowed_user_ids: frozenset[int]  # ALLOWED_USER_IDS; empty means allow everyone
    gigaam_base_url: str = ""
    gigaam_model: str = "gigaam-v3-e2e-rnnt"
    gigaam_api_key: str = field(default="", repr=False)
    gigaam_timeout: float = 300
    asr_provider: str = "gigaam"
    asr_language: str = ""
    asr_timeout: float = 300
    wyoming_host: str = ""
    wyoming_port: int = 10201
    openai_base_url: str = ""
    openai_model: str = "whisper-1"
    openai_api_key: str = field(default="", repr=False)
    openai_stream: bool = False


def _die(message: str) -> NoReturn:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        _die(f"{name} environment variable is not set or empty.")
    return value


def _parse_int(name: str, default: str) -> int:
    raw = os.environ.get(name, default).strip()
    try:
        return int(raw)
    except ValueError:
        _die(f"{name} must be an integer, got: {raw!r}")


def _parse_float(name: str, default: str, *, minimum: float | None = None) -> float:
    raw = os.environ.get(name, default).strip()
    try:
        value = float(raw)
    except ValueError:
        _die(f"{name} must be a number, got: {raw!r}")
    if not math.isfinite(value):
        _die(f"{name} must be a finite number.")
    if minimum is not None and value < minimum:
        _die(f"{name} must be >= {minimum}, got: {value}")
    return value


def _http_url(name: str) -> str:
    value = _require(name)
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname and not (url.query or url.fragment):
            return value.rstrip("/")
    except ValueError:
        pass
    _die(f"{name} must be an HTTP(S) base URL without a query or fragment.")


def _parse_bool(name: str) -> bool:
    value = os.environ.get(name, "false").strip().lower()
    if value in {"true", "1"}:
        return True
    if value in {"false", "0"}:
        return False
    _die(f"{name} must be true or false.")


def _parse_allowed_user_ids() -> frozenset[int]:
    raw = os.environ.get("ALLOWED_USER_IDS", "").strip()
    if not raw:
        return frozenset()
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError:
            _die(
                "ALLOWED_USER_IDS must be comma-separated integers, "
                f"got: {part!r}"
            )
    return frozenset(ids)


def load_config() -> Config:
    """Load and validate configuration from environment variables.

    Returns:
        Config: Validated configuration object.

    Raises:
        SystemExit: If required environment variables are missing.
    """
    bot_token = _require("BOT_TOKEN")

    bot_mode = os.environ.get("BOT_MODE", "polling").strip()
    if bot_mode not in VALID_BOT_MODES:
        _die(
            "BOT_MODE must be one of "
            f"{', '.join(sorted(VALID_BOT_MODES))}, got: {bot_mode!r}"
        )

    webhook_url = os.environ.get("WEBHOOK_URL", "").strip()
    if bot_mode == "webhook" and not webhook_url:
        _die("WEBHOOK_URL environment variable is required when BOT_MODE=webhook.")

    webhook_port = _parse_int("WEBHOOK_PORT", "8443")
    poll_interval = _parse_float("POLL_INTERVAL", "60", minimum=0)

    provider = os.environ.get("ASR_PROVIDER", "gigaam").strip().lower()
    if provider not in VALID_ASR_PROVIDERS:
        _die(f"ASR_PROVIDER must be one of {', '.join(sorted(VALID_ASR_PROVIDERS))}.")

    config = Config(
        asr_provider=provider,
        bot_token=bot_token,
        bot_mode=bot_mode,
        webhook_url=webhook_url,
        webhook_port=webhook_port,
        poll_interval=poll_interval,
        allowed_user_ids=_parse_allowed_user_ids(),
    )

    if provider == "gigaam":
        config.gigaam_base_url = _require("GIGAAM_BASE_URL")
        if not config.gigaam_base_url.startswith(("http://", "https://")):
            _die("GIGAAM_BASE_URL must start with http:// or https://.")
        config.gigaam_model = os.environ.get("GIGAAM_MODEL", "gigaam-v3-e2e-rnnt")
        config.gigaam_api_key = os.environ.get("GIGAAM_API_KEY", "").strip()
        config.gigaam_timeout = _parse_float("GIGAAM_TIMEOUT", "300", minimum=0)
        return config

    config.asr_language = os.environ.get("ASR_LANGUAGE", "").strip()
    config.asr_timeout = _parse_float("ASR_TIMEOUT", "300")
    if config.asr_timeout <= 0:
        _die("ASR_TIMEOUT must be greater than zero.")
    if provider == "wyoming":
        config.wyoming_host = _require("WYOMING_HOST")
        config.wyoming_port = _parse_int("WYOMING_PORT", "10201")
        if not 1 <= config.wyoming_port <= 65535:
            _die("WYOMING_PORT must be between 1 and 65535.")
    else:
        config.openai_base_url = _http_url("OPENAI_BASE_URL")
        config.openai_model = os.environ.get("OPENAI_MODEL", "whisper-1").strip()
        if not config.openai_model:
            _die("OPENAI_MODEL must not be empty.")
        config.openai_api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        config.openai_stream = _parse_bool("OPENAI_STREAM")
    return config
