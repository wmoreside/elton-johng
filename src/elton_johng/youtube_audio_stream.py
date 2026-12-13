import asyncio
import time
from copy import deepcopy
from dataclasses import dataclass
from typing import Self

from yt_dlp import YoutubeDL
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils import DownloadError, ExtractorError, UnavailableVideoError

from elton_johng.youtube_video_url import YouTubeVideoUrl

_YT_DLP_OPTIONS = {
    "format": "bestaudio[protocol=https]/best[protocol=https][acodec!=none]",
    "noplaylist": True,
    "js_runtimes": {"deno": {}, "node": {}},
    "socket_timeout": 15,
    "ignore_no_formats_error": True,
    "no_warnings": True,
    "quiet": True,
}


class YouTubeAudioStreamError(Exception):
    pass


class VideoUnsupported(YouTubeAudioStreamError):
    pass


class VideoUnavailable(YouTubeAudioStreamError):
    pass


class AudioExtractionError(YouTubeAudioStreamError):
    pass


class NoPlayableAudioUrl(AudioExtractionError):
    pass


@dataclass(frozen=True)
class YouTubeAudioStream:
    url: str
    user_agent: str = ""

    @classmethod
    async def from_url(cls, video_url: YouTubeVideoUrl) -> Self:
        try:
            async with asyncio.timeout(60):
                info = await _extract_audio_info_with_retry(video_url.value)
                await _wait_until_ready(info)
                stream_url = info["url"]
                user_agent = info.get("http_headers", {}).get("User-Agent", "")
                return cls(url=stream_url, user_agent=user_agent)
        except YouTubeAudioStreamError:
            raise
        except (DownloadError, ExtractorError, UnavailableVideoError) as exc:
            raise _translate_extraction_error(exc) from exc
        except Exception as exc:
            raise AudioExtractionError("yt-dlp extraction failed") from exc


async def _extract_audio_info_with_retry(url: str) -> dict:
    for delay in (1, 2):
        try:
            return await asyncio.to_thread(_extract_audio_info, url)
        except NoPlayableAudioUrl:
            await asyncio.sleep(delay)

    return await asyncio.to_thread(_extract_audio_info, url)


def _extract_audio_info(url: str) -> dict:
    # YoutubeDL modifies its options in place.
    with YoutubeDL(deepcopy(_YT_DLP_OPTIONS)) as youtube:
        info = youtube.extract_info(url, download=False)

    if not info:
        raise VideoUnavailable("yt-dlp returned no video")

    if info.get("_type", "video") != "video":
        raise VideoUnsupported("Expected a single video")

    if _is_live_or_pending(info):
        raise VideoUnsupported("Live and pending streams not supported")

    stream_url = info.get("url")

    if not stream_url or not stream_url.startswith(("https://", "http://")):
        raise NoPlayableAudioUrl("yt-dlp returned no playable audio URL")

    if info.get("acodec") == "none":
        raise AudioExtractionError("yt-dlp returned a stream without audio")

    return info


async def _wait_until_ready(info: dict) -> None:
    # YouTube may require a pre-roll ad delay before playback.
    delay = (info.get("available_at") or 0) - time.time()
    if delay > 0:
        await asyncio.sleep(delay)


def _is_live_or_pending(info: dict) -> bool:
    return bool(info.get("is_live")) or info.get("live_status") in ("is_live", "is_upcoming", "post_live")


def _translate_extraction_error(exc: Exception) -> YouTubeAudioStreamError:
    if isinstance(exc, DownloadError) and exc.exc_info:
        exc = exc.exc_info[1] or exc

    if _is_video_unavailable(exc):
        return VideoUnavailable("YouTube refused playback")

    return AudioExtractionError("yt-dlp could not extract audio")


def _is_video_unavailable(exc: Exception) -> bool:
    if isinstance(exc, UnavailableVideoError):
        return True

    if isinstance(exc, ExtractorError):
        return exc.expected and not isinstance(exc.cause, RequestError)

    return False
