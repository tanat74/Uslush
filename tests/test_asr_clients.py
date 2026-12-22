import asyncio
import io
import shutil
import wave
from contextlib import asynccontextmanager

import httpx
import pytest
from wyoming.asr import Transcript
from wyoming.audio import AudioChunk, AudioStart
from wyoming.event import async_read_event, async_write_event

from bot import openai, wyoming
from bot.audio import decode_audio


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_openai_transcription(monkeypatch, tmp_path, stream):
    @asynccontextmanager
    async def decode(media, timeout, *, wav):
        assert media == b"telegram media" and wav
        path = tmp_path / "decoded.wav"
        path.write_bytes(b"decoded audio")
        yield path

    async def respond(request):
        assert request.url.path == "/api/v1/audio/transcriptions"
        assert request.headers["authorization"] == "Bearer secret"
        body = await request.aread()
        assert b'filename="audio.wav"' in body and b"decoded audio" in body
        assert b'name="language"\r\n\r\nru\r\n' in body
        assert (b'name="stream"\r\n\r\ntrue\r\n' in body) == stream
        if stream:
            return httpx.Response(200, headers={"content-type": "text/event-stream; charset=utf-8"},
                                  text='data: {"type":"transcript.text.delta",\n'
                                       'data: "delta":"При"}\n\n'
                                       'data: {"type":"transcript.text.done","text":"Привет"}\n\n')
        return httpx.Response(200, json={"text": "Привет"})

    session = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: session)
    monkeypatch.setattr(openai, "decode_audio", decode)
    client = openai.OpenAIClient("http://server/api/v1/", "model", "secret", "ru", 3, stream)
    deltas = []
    assert await client.transcribe(b"telegram media", "video_note", deltas.append) == "Привет"
    assert deltas == (["При"] if stream else [])


@pytest.mark.asyncio
async def test_wyoming_transcription(monkeypatch, tmp_path):
    pcm = b"\x00\x01" * 2000

    @asynccontextmanager
    async def decode(media, timeout):
        path = tmp_path / "audio.pcm"
        path.write_bytes(pcm)
        yield path

    events = []

    async def respond(reader, writer):
        try:
            while (event := await async_read_event(reader)) is not None:
                events.append(event)
                if event.type == "audio-stop":
                    await async_write_event(Transcript(text="Готово").event(), writer)
                    return
        finally:
            writer.close()
            await writer.wait_closed()

    monkeypatch.setattr(wyoming, "decode_audio", decode)
    async with await asyncio.start_server(respond, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = wyoming.WyomingClient("127.0.0.1", port, "ru", 3)
        deltas = []
        assert await client.transcribe(b"media", "voice", deltas.append) == "Готово"

    assert deltas == []
    assert [event.type for event in events] == [
        "transcribe", "audio-start", "audio-chunk", "audio-chunk", "audio-stop",
    ]
    assert events[0].data == {"language": "ru"}
    start = AudioStart.from_event(events[1])
    assert (start.rate, start.width, start.channels) == (16000, 2, 1)
    assert b"".join(AudioChunk.from_event(event).audio for event in events[2:4]) == pcm


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is not installed")
async def test_decode_audio_to_pcm_and_wav():
    source = io.BytesIO()
    with wave.open(source, "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(48000 * 2 * 2))
    async with decode_audio(source.getvalue(), 10) as raw:
        assert raw.stat().st_size == 16000 * 2
    assert not raw.exists()
    async with decode_audio(source.getvalue(), 10, wav=True) as path:
        with wave.open(str(path), "rb") as wav:
            assert (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) == (16000, 2, 1)
            assert wav.getnframes() == 16000
    assert not path.exists()
