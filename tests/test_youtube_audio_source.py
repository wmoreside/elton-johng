import asyncio
import subprocess
import threading
from unittest.mock import Mock

import discord
import pytest

from elton_johng.youtube_audio_source import YouTubeAudioSource, YouTubeAudioSourceError
from elton_johng.youtube_audio_stream import AudioExtractionError, VideoUnavailable, VideoUnsupported
from elton_johng.youtube_video_url import YouTubeVideoUrl

VIDEO = YouTubeVideoUrl("https://youtu.be/abc_DEF-123")
STREAM = "https://media.example/stream?signature=secret"

pytestmark = pytest.mark.usefixtures("extract_info", "ffmpeg")


def input_option(args: list[str], name: str) -> str:
    assert args.count(name) == 1
    index = args.index(name)
    assert index < args.index("-i")
    return args[index + 1]


async def test_from_url_requests_looping_opus_audio_from_ffmpeg(extract_info: Mock, ffmpeg: Mock) -> None:
    source = await YouTubeAudioSource.from_url(VIDEO)
    try:
        extract_info.assert_called_once_with("https://www.youtube.com/watch?v=abc_DEF-123", download=False)
        ffmpeg.assert_called_once()
        args = ffmpeg.call_args.args[0]
        assert args[0] == "ffmpeg"
        assert args.count("-i") == 1
        assert args[args.index("-i") + 1] == STREAM
        assert input_option(args, "-stream_loop") == "-1"
        assert input_option(args, "-rw_timeout") == "15000000"
        for flag in ("-reconnect", "-reconnect_streamed", "-reconnect_on_network_error"):
            assert input_option(args, flag) == "1"
        assert input_option(args, "-reconnect_delay_max") == "5"
        assert input_option(args, "-reconnect_on_http_error") == "500,502,503,504"
        assert "-user_agent" not in args
        assert args[args.index("-f") + 1] == "opus"
        assert source.is_opus()
        ffmpeg.return_value.kill.assert_not_called()
    finally:
        source.cleanup()


async def test_from_url_passes_stream_user_agent_as_one_ffmpeg_input_option(extract_info: Mock, ffmpeg: Mock) -> None:
    extract_info.return_value = {"url": STREAM, "http_headers": {"User-Agent": "Test Agent's Browser"}}

    source = await YouTubeAudioSource.from_url(VIDEO)
    try:
        ffmpeg.assert_called_once()
        assert input_option(ffmpeg.call_args.args[0], "-user_agent") == "Test Agent's Browser"
    finally:
        source.cleanup()


@pytest.mark.parametrize("headers", [[], [b"OpusHead...", b"OpusTags..."]], ids=["audio-only", "with-opus-headers"])
async def test_read_returns_each_audio_packet_once(monkeypatch: pytest.MonkeyPatch, headers: list[bytes]) -> None:
    packets = [*headers, b"first", b"second", b""]
    monkeypatch.setattr(discord.FFmpegOpusAudio, "read", Mock(side_effect=packets))

    source = await YouTubeAudioSource.from_url(VIDEO)
    try:
        assert [source.read(), source.read(), source.read()] == [b"first", b"second", b""]
    finally:
        source.cleanup()


@pytest.mark.parametrize(
    ("info", "error"),
    [
        pytest.param({"is_live": True}, VideoUnsupported, id="live"),
        pytest.param(None, VideoUnavailable, id="unavailable"),
        pytest.param({"url": STREAM, "acodec": "none"}, AudioExtractionError, id="no-audio"),
    ],
)
async def test_from_url_propagates_stream_errors_without_launching_ffmpeg(
    extract_info: Mock, ffmpeg: Mock, info: dict | None, error: type[Exception]
) -> None:
    extract_info.return_value = info

    with pytest.raises(error):
        await YouTubeAudioSource.from_url(VIDEO)

    ffmpeg.assert_not_called()


async def test_from_url_hides_stream_signature_when_ffmpeg_fails_to_launch(ffmpeg: Mock) -> None:
    ffmpeg.side_effect = subprocess.SubprocessError(STREAM)

    with pytest.raises(YouTubeAudioSourceError) as exc:
        await YouTubeAudioSource.from_url(VIDEO)

    ffmpeg.assert_called_once()
    assert "secret" not in str(exc.value)


@pytest.mark.parametrize("last_packet", [b"", OSError("read failed")], ids=["end-of-stream", "read-error"])
async def test_from_url_stops_ffmpeg_when_no_audio_follows_headers(
    monkeypatch: pytest.MonkeyPatch, ffmpeg: Mock, last_packet: bytes | Exception
) -> None:
    monkeypatch.setattr(discord.FFmpegOpusAudio, "read", Mock(side_effect=[b"OpusHead", b"OpusTags", last_packet]))

    with pytest.raises(YouTubeAudioSourceError):
        await YouTubeAudioSource.from_url(VIDEO)

    ffmpeg.return_value.kill.assert_called_once()


async def test_from_url_stops_ffmpeg_if_cancelled_during_launch(ffmpeg: Mock) -> None:
    loop = asyncio.get_running_loop()
    launching = asyncio.Event()
    finish_launch = threading.Event()

    def on_launch(*args: object, **kwargs: object) -> Mock:
        loop.call_soon_threadsafe(launching.set)
        finish_launch.wait(timeout=2)
        return ffmpeg.return_value

    ffmpeg.side_effect = on_launch
    task = asyncio.create_task(YouTubeAudioSource.from_url(VIDEO))
    try:
        await asyncio.wait_for(launching.wait(), timeout=1)
        task.cancel()
        await asyncio.sleep(0)
    finally:
        finish_launch.set()

    with pytest.raises(asyncio.CancelledError):
        await task

    ffmpeg.return_value.kill.assert_called_once()


async def test_from_url_stops_ffmpeg_if_cancelled_while_waiting_for_audio(
    monkeypatch: pytest.MonkeyPatch, ffmpeg: Mock
) -> None:
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    stopped = threading.Event()

    def on_read(self: discord.FFmpegOpusAudio) -> bytes:
        loop.call_soon_threadsafe(started.set)
        stopped.wait(timeout=2)
        return b""

    monkeypatch.setattr(discord.FFmpegOpusAudio, "read", on_read)
    ffmpeg.return_value.kill.side_effect = stopped.set
    task = asyncio.create_task(YouTubeAudioSource.from_url(VIDEO))
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    ffmpeg.return_value.kill.assert_called_once()
