import asyncio
import logging
from concurrent.futures import Future
from typing import cast

import discord

from elton_johng.playback_session import PlaybackSession
from elton_johng.youtube_audio_source import YouTubeAudioSource
from elton_johng.youtube_video_url import YouTubeVideoUrl

_logger = logging.getLogger(__name__)


class VoiceConnectionError(Exception):
    pass


class PlaybackStartError(Exception):
    pass


class VoiceDisconnectionError(Exception):
    pass


class PlaybackManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._current_session: PlaybackSession | None = None

    async def play(self, channel: discord.VoiceChannel, url: YouTubeVideoUrl) -> None:
        async with self._lock:
            audio_source = await YouTubeAudioSource.from_url(url)
            self._current_session = None
            voice_client = None

            try:
                voice_client = await _connect(channel)
                session = PlaybackSession(voice_client, audio_source)
                self._start_playback(session)
            except BaseException:
                await _cleanup_failed_playback(voice_client or channel.guild.voice_client, audio_source)
                raise

            self._current_session = session

    async def stop(self, guild: discord.Guild) -> bool:
        async with self._lock:
            self._current_session = None
            voice_client = guild.voice_client

            if voice_client is None:
                return False

            try:
                await voice_client.disconnect(force=True)
            except Exception as exc:
                raise VoiceDisconnectionError from exc

            return True

    def _start_playback(self, session: PlaybackSession) -> None:
        loop = asyncio.get_running_loop()

        async def on_playback_finished(session: PlaybackSession, error: Exception | None) -> None:
            async with self._lock:
                if self._current_session is not session:
                    return

                self._current_session = None
                client = session.voice_client
                if client.guild.voice_client is not client:
                    return

                _logger.error("Playback ended unexpectedly", exc_info=error)
                await _disconnect_after_failure(client)

        def on_audio_thread_finished(error: Exception | None) -> Future[None]:
            return asyncio.run_coroutine_threadsafe(on_playback_finished(session, error), loop)

        try:
            session.voice_client.play(session.audio_source, after=on_audio_thread_finished)
        except Exception as exc:
            raise PlaybackStartError from exc


async def _connect(channel: discord.VoiceChannel) -> discord.VoiceClient:
    voice_client = cast(discord.VoiceClient | None, channel.guild.voice_client)

    try:
        if voice_client is not None:
            if voice_client.channel == channel:
                voice_client.stop()
                return voice_client

            await voice_client.disconnect(force=True)

        voice_client = await channel.connect()
    except Exception as exc:
        raise VoiceConnectionError from exc

    if voice_client.channel != channel:
        raise VoiceConnectionError("Connected to the wrong voice channel")

    return voice_client


async def _cleanup_failed_playback(client: discord.VoiceProtocol | None, source: YouTubeAudioSource) -> None:
    try:
        await _disconnect_after_failure(client)
    finally:
        try:
            await asyncio.to_thread(source.cleanup)
        except Exception:
            _logger.exception("Failed to clean up the audio source")


async def _disconnect_after_failure(client: discord.VoiceProtocol | None) -> None:
    if client is None:
        return

    try:
        await client.disconnect(force=True)
    except Exception:
        _logger.exception("Failed to disconnect from the voice channel")
