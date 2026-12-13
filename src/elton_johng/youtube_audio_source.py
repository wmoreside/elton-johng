import asyncio
import shlex
from contextlib import suppress
from typing import Self

import discord

from elton_johng.youtube_audio_stream import YouTubeAudioStream
from elton_johng.youtube_video_url import YouTubeVideoUrl


class YouTubeAudioSourceError(Exception):
    pass


class YouTubeAudioSource(discord.FFmpegOpusAudio):
    _first_packet: bytes | None = None

    @classmethod
    async def from_url(cls, url: YouTubeVideoUrl) -> Self:
        stream = await YouTubeAudioStream.from_url(url)

        try:
            async with asyncio.timeout(20):
                return await cls._create_source_and_wait_until_ready(stream)
        except YouTubeAudioSourceError:
            raise
        except Exception as exc:
            raise YouTubeAudioSourceError("FFmpeg startup failed") from exc

    def read(self) -> bytes:
        # If we have the first packet, return it so that Discord can process it.
        # Then, set it to None so that subsequent reads process as normal.
        if self._first_packet is not None:
            packet = self._first_packet
            self._first_packet = None
            return packet

        return super().read()

    @classmethod
    async def _create_source_and_wait_until_ready(cls, stream: YouTubeAudioStream) -> Self:
        source_creation_task = cls._create_source(stream)

        try:
            source = await asyncio.shield(source_creation_task)
            source._first_packet = await asyncio.to_thread(source._read_first_packet)
            return source
        except BaseException:
            await cls._cleanup_failed_source(source_creation_task)
            raise

    @classmethod
    def _create_source(cls, stream: YouTubeAudioStream) -> asyncio.Task[Self]:
        return asyncio.create_task(
            asyncio.to_thread(
                cls,
                stream.url,
                before_options=_build_ffmpeg_before_options(stream),
                options="-vn -loglevel quiet",
            )
        )

    @classmethod
    async def _cleanup_failed_source(cls, source_creation_task: asyncio.Task[Self]) -> None:
        with suppress(Exception):
            source = await source_creation_task
            await asyncio.to_thread(source.cleanup)

    def _read_first_packet(self) -> bytes:
        while packet := super().read():
            if not packet.startswith((b"OpusHead", b"OpusTags")):
                return packet

        raise YouTubeAudioSourceError("FFmpeg ended before producing audio") from self._current_error


def _build_ffmpeg_before_options(stream: YouTubeAudioStream) -> str:
    options = ["-stream_loop", "-1", "-rw_timeout", "15000000"]
    options.extend(["-reconnect", "1", "-reconnect_streamed", "1"])
    options.extend(["-reconnect_on_network_error", "1", "-reconnect_delay_max", "5"])
    options.extend(["-reconnect_on_http_error", "500,502,503,504"])

    if stream.user_agent:
        options.extend(["-user_agent", stream.user_agent])

    return shlex.join(options)
