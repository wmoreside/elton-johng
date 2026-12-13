import asyncio
import time
from collections.abc import Callable
from unittest.mock import MagicMock, Mock, call

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.networking.exceptions import TransportError
from yt_dlp.utils import DownloadError, ExtractorError, UnavailableVideoError

from elton_johng.youtube_audio_stream import (
    AudioExtractionError,
    NoPlayableAudioUrl,
    VideoUnavailable,
    VideoUnsupported,
    YouTubeAudioStream,
)
from elton_johng.youtube_video_url import YouTubeVideoUrl

VIDEO = YouTubeVideoUrl("https://youtu.be/abc_DEF-123")
WATCH_URL = "https://www.youtube.com/watch?v=abc_DEF-123"
STREAM = "https://media.example/stream?signature=secret"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[], float]:
    now = 100.0

    async def on_sleep(delay: float) -> None:
        nonlocal now
        now += delay

    monkeypatch.setattr(time, "time", lambda: now)
    monkeypatch.setattr(asyncio, "sleep", on_sleep)
    return time.time


async def test_from_url_extracts_a_single_video_without_downloading(youtube: MagicMock, extract_info: Mock) -> None:
    extract_info.return_value = {"url": STREAM}

    stream = await YouTubeAudioStream.from_url(VIDEO)

    extract_info.assert_called_once_with(WATCH_URL, download=False)
    options = youtube.call_args.args[0]
    assert options["noplaylist"] is True
    assert set(options["js_runtimes"]) == {"deno", "node"}
    assert stream.url == STREAM
    assert stream.user_agent == ""


@pytest.mark.parametrize(
    ("available", "expected_url"),
    [
        pytest.param(["audio", "combined"], "https://media.example/audio.m4a", id="prefer-audio-only"),
        pytest.param(["hls", "combined"], "https://media.example/combined.mp4", id="fall-back-to-combined"),
        pytest.param(["hls", "http", "http_combined"], None, id="no-direct-https"),
        pytest.param(["video"], None, id="video-only"),
    ],
)
async def test_from_url_selects_direct_https_audio(
    monkeypatch: pytest.MonkeyPatch, clock: Callable[[], float], available: list[str], expected_url: str | None
) -> None:
    streams = {
        "audio": {"url": "https://media.example/audio.m4a", "acodec": "aac", "vcodec": "none"},
        "combined": {"url": "https://media.example/combined.mp4", "acodec": "aac", "vcodec": "h264"},
        "video": {"url": "https://media.example/video.mp4", "acodec": "none", "vcodec": "h264"},
        "hls": {"url": "https://media.example/audio.m3u8", "acodec": "aac", "vcodec": "none"},
        "http": {"url": "http://media.example/audio.m4a", "acodec": "aac", "vcodec": "none"},
        "http_combined": {"url": "http://media.example/combined.mp4", "acodec": "aac", "vcodec": "h264"},
    }

    def on_extract_info(self: YoutubeDL, url: str, *, download: bool) -> dict:
        formats = [{"format_id": name, **streams[name]} for name in available]
        return self.process_video_result({"id": "test", "title": "Test", "formats": formats}, download=False)

    monkeypatch.setattr(YoutubeDL, "extract_info", on_extract_info)

    if expected_url is None:
        with pytest.raises(NoPlayableAudioUrl):
            await YouTubeAudioStream.from_url(VIDEO)
    else:
        stream = await YouTubeAudioStream.from_url(VIDEO)
        assert stream.url == expected_url


@pytest.mark.parametrize(
    ("info", "error"),
    [
        pytest.param({"_type": "playlist", "entries": []}, VideoUnsupported, id="playlist"),
        pytest.param({"is_live": True, "url": STREAM}, VideoUnsupported, id="is-live-flag"),
        pytest.param({"live_status": "is_live", "url": STREAM}, VideoUnsupported, id="live"),
        pytest.param({"live_status": "is_upcoming", "url": STREAM}, VideoUnsupported, id="upcoming"),
        pytest.param({"live_status": "post_live", "url": STREAM}, VideoUnsupported, id="post-live"),
        pytest.param(None, VideoUnavailable, id="unavailable"),
        pytest.param({"url": STREAM, "acodec": "none"}, AudioExtractionError, id="no-audio"),
    ],
)
async def test_from_url_rejects_unplayable_results_without_retrying(
    extract_info: Mock, info: dict | None, error: type[Exception]
) -> None:
    extract_info.return_value = info

    with pytest.raises(error):
        await YouTubeAudioStream.from_url(VIDEO)

    extract_info.assert_called_once_with(WATCH_URL, download=False)


@pytest.mark.parametrize(
    ("available_at", "expected_attempts"),
    [(101, [100, 101]), (103, [100, 101, 103])],
    ids=["first-retry", "second-retry"],
)
async def test_from_url_retries_missing_audio_url_until_a_stream_is_available(
    extract_info: Mock, clock: Callable[[], float], available_at: int, expected_attempts: list[int]
) -> None:
    attempts = []

    def on_extract_info(url: str, *, download: bool) -> dict:
        attempts.append(clock())
        return {"url": STREAM} if clock() >= available_at else {"id": "abc_DEF-123"}

    extract_info.side_effect = on_extract_info

    stream = await YouTubeAudioStream.from_url(VIDEO)

    assert stream.url == STREAM
    assert extract_info.call_args_list == [call(WATCH_URL, download=False)] * len(expected_attempts)
    assert attempts == expected_attempts


@pytest.mark.parametrize("info", [{"id": "abc_DEF-123"}, {"url": "file:///local"}], ids=["missing-url", "local-file"])
async def test_from_url_raises_no_playable_audio_url_after_three_attempts(
    extract_info: Mock, clock: Callable[[], float], info: dict
) -> None:
    extract_info.return_value = info

    with pytest.raises(NoPlayableAudioUrl):
        await YouTubeAudioStream.from_url(VIDEO)

    assert extract_info.call_args_list == [call(WATCH_URL, download=False)] * 3
    assert clock() == 103


@pytest.mark.parametrize(
    ("cause", "error"),
    [
        pytest.param(
            DownloadError(STREAM, (ExtractorError, ExtractorError("Private video", expected=True), None)),
            VideoUnavailable,
            id="private-video",
        ),
        pytest.param(DownloadError(STREAM), AudioExtractionError, id="download"),
        pytest.param(UnavailableVideoError(STREAM), VideoUnavailable, id="unavailable"),
        pytest.param(ExtractorError(STREAM, expected=False), AudioExtractionError, id="unexpected-extractor-error"),
        pytest.param(
            ExtractorError(STREAM, expected=True, cause=TransportError("Timeout")),
            AudioExtractionError,
            id="network",
        ),
        pytest.param(OSError(STREAM), AudioExtractionError, id="os-error"),
    ],
)
async def test_from_url_translates_extraction_errors_without_exposing_the_stream_signature(
    extract_info: Mock, cause: Exception, error: type[Exception]
) -> None:
    extract_info.side_effect = cause

    with pytest.raises(error) as exc:
        await YouTubeAudioStream.from_url(VIDEO)

    extract_info.assert_called_once_with(WATCH_URL, download=False)
    assert "secret" not in str(exc.value)


@pytest.mark.parametrize(("available_at", "ready_at"), [(105, 105), (95, 100)], ids=["pre-roll", "already-available"])
async def test_from_url_waits_until_stream_is_available(
    extract_info: Mock, clock: Callable[[], float], available_at: int, ready_at: int
) -> None:
    extract_info.return_value = {
        "url": STREAM,
        "available_at": available_at,
        "http_headers": {"User-Agent": "test agent"},
    }

    stream = await YouTubeAudioStream.from_url(VIDEO)

    assert clock() == ready_at
    assert stream.url == STREAM
    assert stream.user_agent == "test agent"
