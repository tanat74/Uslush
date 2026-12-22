"""Shared transcription contract and provider selection."""

from collections.abc import Callable
from typing import Protocol

from bot.config import Config


class Transcriber(Protocol):
    async def transcribe(
        self, audio_bytes: bytes, media_type: str, on_delta: Callable[[str], None]
    ) -> str: ...


class TranscriptionTimeoutError(RuntimeError):
    pass


class AsrUnavailableError(RuntimeError):
    pass


def create_transcriber(config: Config) -> Transcriber:
    if config.asr_provider == "gigaam":
        from bot.gigaam import GigaAMClient

        return GigaAMClient(config.gigaam_base_url, config.gigaam_model,
                            config.gigaam_api_key, config.gigaam_timeout)
    if config.asr_provider == "openai":
        from bot.openai import OpenAIClient

        return OpenAIClient(config.openai_base_url, config.openai_model,
                            config.openai_api_key, config.asr_language,
                            config.asr_timeout, config.openai_stream)
    if config.asr_provider == "wyoming":
        from bot.wyoming import WyomingClient

        return WyomingClient(config.wyoming_host, config.wyoming_port,
                             config.asr_language, config.asr_timeout)
    raise ValueError(f"Unknown ASR provider: {config.asr_provider!r}")
