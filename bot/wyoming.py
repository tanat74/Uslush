"""Direct Wyoming TCP client for Pulsar and other ASR servers."""

import asyncio
from collections.abc import Callable
from pathlib import Path

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.error import Error

from bot.asr import AsrUnavailableError, TranscriptionTimeoutError
from bot.audio import PCM_CHANNELS, PCM_RATE, PCM_WIDTH, decode_audio

CHUNK_SIZE = 3200  # 100 ms of mono PCM


class WyomingClient:
    def __init__(self, host: str, port: int, language: str, timeout: float):
        self.host = host
        self.port = port
        self.language = language or None
        self.timeout = timeout

    async def transcribe(
        self, audio_bytes: bytes, media_type: str, on_delta: Callable[[str], None]
    ) -> str:
        async with decode_audio(audio_bytes, self.timeout) as pcm_path:
            try:
                async with asyncio.timeout(self.timeout):
                    return await self._exchange(pcm_path)
            except TimeoutError as exc:
                raise TranscriptionTimeoutError("Wyoming timed out") from exc
            except (OSError, EOFError) as exc:
                raise AsrUnavailableError("Wyoming connection failed") from exc

    async def _exchange(self, pcm_path: Path) -> str:
        async with AsyncTcpClient(self.host, self.port) as client:
            # Omitting the name lets the server select its default model.
            await client.write_event(Transcribe(language=self.language).event())
            await client.write_event(AudioStart(PCM_RATE, PCM_WIDTH, PCM_CHANNELS).event())
            with pcm_path.open("rb") as pcm:
                while chunk := pcm.read(CHUNK_SIZE):
                    await client.write_event(
                        AudioChunk(PCM_RATE, PCM_WIDTH, PCM_CHANNELS, chunk).event()
                    )
            await client.write_event(AudioStop().event())

            while (event := await client.read_event()) is not None:
                if Transcript.is_type(event.type):
                    return Transcript.from_event(event).text
                if Error.is_type(event.type):
                    error = Error.from_event(event)
                    raise RuntimeError(f"Wyoming transcription error ({error.code}): {error.text}")

        raise AsrUnavailableError("Wyoming connection closed before sending a transcript")
