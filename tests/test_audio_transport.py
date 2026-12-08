"""Transport contract of the audio-service client over a real Unix socket (Linux only).

Independent of the HTTP library behind ``voicecmd._post``.
"""

import asyncio
import json
import os
import socket
import tempfile

import pytest
from aiohttp import web

from aibot.modules.voice.application import voicecmd

pytestmark = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX") or os.name == "nt", reason="needs Unix sockets"
)


def run(handler, scenario, monkeypatch):
    async def main():
        seen = []

        async def record(request):
            seen.append(
                {
                    "method": request.method,
                    "path": request.path,
                    "host": request.headers.get("Host"),
                    "type": request.content_type,
                    "body": await request.read(),
                }
            )
            return await handler(request)

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", record)
        runner = web.AppRunner(app)
        await runner.setup()
        path = os.path.join(tempfile.mkdtemp(), "audio.sock")
        await web.UnixSite(runner, path).start()
        monkeypatch.setattr(voicecmd.config, "AUDIO_SOCK", path, raising=False)
        try:
            return await scenario(), seen
        finally:
            await runner.cleanup()

    return asyncio.run(main())


def reply(status=200, text="{}"):
    async def handler(_request):
        return web.Response(status=status, text=text, content_type="text/plain")

    return handler


def test_post_goes_over_the_socket(monkeypatch):
    result, seen = run(
        reply(200, '{"path": "/tmp/a.ogg"}'),
        lambda: voicecmd._post("/tts/azure", {"text": "salom ü", "voice": "madina"}),
        monkeypatch,
    )
    assert result == {"path": "/tmp/a.ogg"}  # noqa: S108 - fake path in a test
    assert seen == [
        {
            "method": "POST",
            "path": "/tts/azure",
            "host": "kurigram-audio",
            "type": "application/json",
            "body": seen[0]["body"],
        }
    ]
    assert json.loads(seen[0]["body"]) == {"text": "salom ü", "voice": "madina"}


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (400, '{"detail": "bad voice"}', "bad voice"),
        (500, "plain failure", "plain failure"),
        (503, "x" * 400, "x" * 150),
    ],
)
def test_error_status_is_an_audio_error(monkeypatch, status, body, message):
    async def scenario():
        with pytest.raises(voicecmd.AudioError) as err:
            await voicecmd._post("/stt/aisha", {})
        return str(err.value)

    result, _ = run(reply(status, body), scenario, monkeypatch)
    assert result == message


def test_non_json_success_is_a_value_error(monkeypatch):
    async def scenario():
        with pytest.raises(ValueError):  # noqa: PT011 - any ValueError from the parser is the behaviour under test
            await voicecmd._post("/tts/mms", {})
        return True

    assert run(reply(200, ""), scenario, monkeypatch)[0]


def test_azure_failure_falls_back_to_mms(monkeypatch):
    async def handler(request):
        if request.path == "/tts/azure":
            return web.Response(status=500, text='{"detail": "key expired"}')
        return web.Response(text='{"path": "/tmp/b.ogg"}')

    result, seen = run(handler, lambda: voicecmd._synthesize("salom", "madina"), monkeypatch)
    assert result == {"path": "/tmp/b.ogg"}  # noqa: S108 - fake path in a test
    assert [s["path"] for s in seen] == ["/tts/azure", "/tts/mms"]
    assert json.loads(seen[1]["body"])["voice"] == "female"


def test_missing_socket_is_an_audio_error(monkeypatch):
    monkeypatch.setattr(voicecmd.config, "AUDIO_SOCK", "/nonexistent/audio.sock", raising=False)
    with pytest.raises(voicecmd.AudioError, match="socket topilmadi"):
        asyncio.run(voicecmd._post("/tts/mms", {}))
