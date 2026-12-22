import pytest

from bot.asr import create_transcriber
from bot.config import load_config
from bot.openai import OpenAIClient
from bot.wyoming import WyomingClient


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-secret-token")
    monkeypatch.setenv("GIGAAM_BASE_URL", "http://asr:8770")
    for key in ("BOT_MODE", "WEBHOOK_URL", "WEBHOOK_PORT", "ALLOWED_USER_IDS",
                "POLL_INTERVAL", "GIGAAM_MODEL", "GIGAAM_API_KEY", "GIGAAM_TIMEOUT",
                "ASR_PROVIDER", "ASR_LANGUAGE", "ASR_TIMEOUT", "WYOMING_HOST",
                "WYOMING_PORT", "OPENAI_BASE_URL", "OPENAI_MODEL", "OPENAI_API_KEY",
                "OPENAI_STREAM"):
        monkeypatch.delenv(key, raising=False)


def test_defaults():
    cfg = load_config()
    assert cfg.asr_provider == "gigaam"
    assert cfg.bot_mode == "polling"
    assert cfg.gigaam_base_url == "http://asr:8770"
    assert cfg.gigaam_model == "gigaam-v3-e2e-rnnt"
    assert cfg.gigaam_timeout == 300
    assert cfg.poll_interval == 60
    assert cfg.webhook_port == 8443
    assert not cfg.allowed_user_ids


def test_overrides(monkeypatch):
    values = {"BOT_MODE": "webhook", "WEBHOOK_URL": "https://example.com/bot",
              "WEBHOOK_PORT": "9000", "GIGAAM_MODEL": "custom", "GIGAAM_TIMEOUT": "45.5",
              "GIGAAM_API_KEY": "secret-key", "ALLOWED_USER_IDS": "11, 22, 22",
              "POLL_INTERVAL": "2.5"}
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    cfg = load_config()
    assert cfg.webhook_url == values["WEBHOOK_URL"] and cfg.webhook_port == 9000
    assert cfg.gigaam_model == "custom" and cfg.gigaam_timeout == 45.5
    assert cfg.gigaam_api_key == "secret-key"
    assert cfg.allowed_user_ids == {11, 22} and cfg.poll_interval == 2.5
    assert cfg.bot_token not in repr(cfg) and cfg.gigaam_api_key not in repr(cfg)


@pytest.mark.parametrize(("key", "value"), [
    ("BOT_TOKEN", None), ("BOT_TOKEN", " "), ("GIGAAM_BASE_URL", None),
    ("GIGAAM_BASE_URL", " "), ("GIGAAM_BASE_URL", "ftp://asr"),
    ("BOT_MODE", "unknown"), ("BOT_MODE", "webhook"), ("WEBHOOK_PORT", "bad"),
    ("POLL_INTERVAL", "-1"), ("POLL_INTERVAL", "bad"), ("ALLOWED_USER_IDS", "1,bad"),
    ("GIGAAM_TIMEOUT", "-1"), ("GIGAAM_TIMEOUT", "bad"),
])
def test_invalid_configuration(monkeypatch, key, value):
    if value is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit):
        load_config()


def test_wyoming_settings_without_gigaam(monkeypatch):
    monkeypatch.delenv("GIGAAM_BASE_URL")
    monkeypatch.setenv("GIGAAM_TIMEOUT", "unused")
    monkeypatch.setenv("ASR_PROVIDER", "wyoming")
    monkeypatch.setenv("WYOMING_HOST", "192.168.88.140")
    monkeypatch.setenv("ASR_LANGUAGE", "ru")
    client = create_transcriber(load_config())
    assert isinstance(client, WyomingClient)
    assert (client.host, client.port, client.language, client.timeout) == (
        "192.168.88.140", 10201, "ru", 300,
    )


def test_openai_settings_without_gigaam(monkeypatch):
    monkeypatch.delenv("GIGAAM_BASE_URL")
    monkeypatch.setenv("ASR_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://asr:8000")
    monkeypatch.setenv("OPENAI_API_KEY", "private-key")
    monkeypatch.setenv("OPENAI_STREAM", "true")
    config = load_config()
    client = create_transcriber(config)
    assert isinstance(client, OpenAIClient)
    assert client.url == "http://asr:8000/v1/audio/transcriptions"
    assert client.form == {"model": "whisper-1", "response_format": "json", "stream": "true"}
    assert "private-key" not in repr(config)


@pytest.mark.parametrize(("provider", "key", "value"), [
    ("unknown", "ASR_TIMEOUT", "300"),
    ("wyoming", "WYOMING_HOST", ""),
    ("wyoming", "WYOMING_PORT", "65536"),
    ("wyoming", "ASR_TIMEOUT", "nan"),
    ("openai", "OPENAI_BASE_URL", "ftp://asr"),
    ("openai", "OPENAI_STREAM", "maybe"),
])
def test_invalid_provider_settings(monkeypatch, provider, key, value):
    monkeypatch.setenv("ASR_PROVIDER", provider)
    monkeypatch.setenv("WYOMING_HOST", "asr")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://asr:8000")
    monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit):
        load_config()
