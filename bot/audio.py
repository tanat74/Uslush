"""Decode Telegram media to signed 16-bit, 16 kHz, mono PCM."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory

from bot.asr import TranscriptionTimeoutError

PCM_RATE = 16000
PCM_WIDTH = 2
PCM_CHANNELS = 1


@asynccontextmanager
async def decode_audio(
    media: bytes, timeout: float, *, wav: bool = False
) -> AsyncIterator[Path]:
    """Keep the decoded recording on disk for the duration of the request."""
    with TemporaryDirectory(prefix="uslush-") as directory:
        source = Path(directory) / "media"
        target = Path(directory) / ("audio.wav" if wav else "audio.pcm")
        source.write_bytes(media)

        # A seekable cache handles containers such as MP4 with metadata at the end.
        # Only the uploaded input is available to demuxers, with no file/URL access.
        with source.open("rb") as input_file:
            process = await asyncio.create_subprocess_exec(
                "ffmpeg", "-nostdin", "-loglevel", "error",
                "-protocol_whitelist", "cache,pipe", "-read_ahead_limit", "-1",
                "-i", "cache:pipe:0", "-map", "0:a:0", "-map_metadata", "-1",
                "-c:a", "pcm_s16le", "-ar", str(PCM_RATE), "-ac", str(PCM_CHANNELS),
                "-abort_on", "empty_output",
                "-f", "wav" if wav else "s16le", str(target),
                stdin=input_file, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            communication = asyncio.create_task(process.communicate())
            try:
                async with asyncio.timeout(timeout):
                    _, stderr = await asyncio.shield(communication)
            except TimeoutError as exc:
                raise TranscriptionTimeoutError("FFmpeg timed out") from exc
            finally:
                if not communication.done():
                    with suppress(ProcessLookupError):
                        process.kill()
                    await communication

        if process.returncode != 0:
            raise RuntimeError(f"FFmpeg could not decode audio: {stderr.decode(errors='replace').strip()}")
        yield target
