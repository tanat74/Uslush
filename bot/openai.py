"""Client for OpenAI-compatible audio transcriptions over HTTP."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from urllib.parse import urlsplit

import httpx

from bot.asr import AsrUnavailableError, TranscriptionTimeoutError
from bot.audio import decode_audio


async def _sse_data(response: httpx.Response) -> AsyncIterator[str]:
    data: list[str] = []
    async for line in response.aiter_lines():
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            yield "\n".join(data)
            data.clear()


class OpenAIClient:
    def __init__(self, base_url: str, model: str, api_key: str,
                 language: str, timeout: float, stream: bool):
        base_url = base_url.rstrip("/")
        if not urlsplit(base_url).path:
            base_url += "/v1"
        self.url = base_url + "/audio/transcriptions"
        self.headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.form = {"model": model, "response_format": "json"}
        if language:
            self.form["language"] = language
        if stream:
            self.form["stream"] = "true"
        self.timeout = timeout

    async def transcribe(
        self, audio_bytes: bytes, media_type: str, on_delta: Callable[[str], None]
    ) -> str:
        async with decode_audio(audio_bytes, self.timeout, wav=True) as wav_path:
            try:
                async with asyncio.timeout(self.timeout), httpx.AsyncClient(timeout=self.timeout) as client:
                    with wav_path.open("rb") as wav:
                        async with client.stream(
                            "POST", self.url, headers=self.headers, data=self.form,
                            files={"file": ("audio.wav", wav, "audio/wav")},
                        ) as response:
                            if response.status_code >= 500:
                                raise AsrUnavailableError(f"OpenAI HTTP {response.status_code}")
                            response.raise_for_status()
                            content_type = response.headers.get("content-type", "")
                            if content_type.partition(";")[0].strip().lower() == "text/event-stream":
                                return await self._transcribe_sse(response, on_delta)
                            await response.aread()
                            result = response.json()
                            if isinstance(result, dict) and isinstance(result.get("text"), str):
                                return result["text"]
                            raise RuntimeError("OpenAI response has no transcription text")
            except (TimeoutError, httpx.TimeoutException) as exc:
                raise TranscriptionTimeoutError("OpenAI transcription timed out") from exc
            except httpx.TransportError as exc:
                raise AsrUnavailableError("OpenAI connection failed") from exc

    async def _transcribe_sse(
        self, response: httpx.Response, on_delta: Callable[[str], None]
    ) -> str:
        deltas: list[str] = []
        async for payload in _sse_data(response):
            if payload == "[DONE]":
                return "".join(deltas)
            event = json.loads(payload)
            event_type = event.get("type")
            if "error" in event or event_type == "error":
                raise RuntimeError("OpenAI reported a transcription error")
            if event_type == "transcript.text.delta":
                delta = event["delta"]
                deltas.append(delta)
                on_delta(delta)
            elif event_type == "transcript.text.done":
                return event["text"]
        raise RuntimeError("OpenAI stream ended without a final event")
