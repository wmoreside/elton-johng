import asyncio
import logging
import subprocess
from collections.abc import Awaitable, Callable
from typing import cast
from unittest.mock import Mock

import discord
import pytest

from elton_johng.playback_cog import PlaybackCog
from elton_johng.playback_manager import (
    PlaybackManager,
    PlaybackStartError,
    VoiceConnectionError,
    VoiceDisconnectionError,
)
from elton_johng.youtube_audio_source import YouTubeAudioSourceError
from elton_johng.youtube_audio_stream import AudioExtractionError

URL = "https://youtu.be/abc_DEF-123"
NOW_PLAYING = "Now playing: https://www.youtube.com/watch?v=abc_DEF-123"


@pytest.fixture
def cog(extract_info: Mock, ffmpeg: Mock) -> PlaybackCog:
    return PlaybackCog(PlaybackManager())


@pytest.fixture
def channel() -> Mock:
    guild = Mock(spec=discord.Guild, voice_client=None)
    channel = Mock(spec=discord.VoiceChannel, guild=guild)
    channel.permissions_for.return_value = discord.Permissions(connect=True, speak=True)
    channel.connect.return_value = Mock(spec=discord.VoiceClient, channel=channel, guild=guild)

    async def on_connect() -> Mock:
        guild.voice_client = channel.connect.return_value
        return guild.voice_client

    channel.connect.side_effect = on_connect
    return channel


@pytest.fixture
def interaction(channel: Mock) -> Mock:
    interaction = Mock(spec=discord.Interaction, guild=channel.guild)
    interaction.user = Mock(spec=discord.Member, voice=Mock(channel=channel))
    interaction.response = Mock(spec=discord.InteractionResponse)
    return interaction


async def play(cog: PlaybackCog, interaction: Mock, url: str = URL) -> None:
    callback = cast(Callable[[PlaybackCog, discord.Interaction, str], Awaitable[None]], cog.play.callback)
    await callback(cog, interaction, url)


async def stop(cog: PlaybackCog, interaction: Mock) -> None:
    callback = cast(Callable[[PlaybackCog, discord.Interaction], Awaitable[None]], cog.stop.callback)
    await callback(cog, interaction)


def assert_immediate_response(interaction: Mock, message: str) -> None:
    interaction.response.send_message.assert_awaited_once_with(message)
    interaction.response.defer.assert_not_called()
    interaction.edit_original_response.assert_not_called()


def assert_deferred_response(interaction: Mock, message: str) -> None:
    interaction.response.defer.assert_awaited_once_with()
    interaction.edit_original_response.assert_awaited_once_with(content=message)
    interaction.response.send_message.assert_not_called()


def assert_logged_error(caplog: pytest.LogCaptureFixture, error: type[Exception]) -> None:
    errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert len(errors) == 1
    assert errors[0].exc_info and isinstance(errors[0].exc_info[1], error)


@pytest.mark.parametrize(
    ("url", "watch_url"),
    [
        ("https://youtu.be/abc_DEF-123", "https://www.youtube.com/watch?v=abc_DEF-123"),
        ("https://youtube.com/shorts/12345678901", "https://www.youtube.com/watch?v=12345678901"),
    ],
)
async def test_play_starts_requested_video_in_original_voice_channel(
    cog: PlaybackCog, interaction: Mock, channel: Mock, extract_info: Mock, url: str, watch_url: str
) -> None:
    async def on_defer() -> None:
        interaction.user.voice.channel = None

    interaction.response.defer.side_effect = on_defer
    await play(cog, interaction, url)

    extract_info.assert_called_once_with(watch_url, download=False)
    channel.connect.assert_awaited_once()
    client = interaction.guild.voice_client
    client.play.assert_called_once()
    source = client.play.call_args.args[0]
    assert source.read() == b"audio"
    assert_deferred_response(interaction, f"Now playing: {watch_url}")


async def test_play_rejects_invalid_youtube_url(
    cog: PlaybackCog, interaction: Mock, channel: Mock, extract_info: Mock
) -> None:
    await play(cog, interaction, "https://example.org/watch?v=abc_DEF-123")

    assert_immediate_response(interaction, "Please provide a valid YouTube video link.")
    extract_info.assert_not_called()
    channel.connect.assert_not_called()


@pytest.mark.parametrize(
    "user", [Mock(spec=discord.Member, voice=None), Mock(spec=discord.User)], ids=["member_outside_voice", "non_member"]
)
async def test_play_requires_a_voice_channel(
    cog: PlaybackCog, interaction: Mock, user: Mock, extract_info: Mock
) -> None:
    interaction.user = user

    await play(cog, interaction)

    assert_immediate_response(interaction, "Join a voice channel first.")
    extract_info.assert_not_called()


async def test_play_rejects_stage_channel(cog: PlaybackCog, interaction: Mock, extract_info: Mock) -> None:
    stage = Mock(spec=discord.StageChannel, guild=interaction.guild)
    interaction.user.voice.channel = stage

    await play(cog, interaction)

    assert_immediate_response(interaction, "Stage channels aren't supported. Join a regular voice channel.")
    extract_info.assert_not_called()
    stage.connect.assert_not_called()


@pytest.mark.parametrize(("connect", "speak"), [(True, False), (False, True)], ids=["missing_speak", "missing_connect"])
async def test_play_rejects_missing_bot_permissions(
    cog: PlaybackCog, interaction: Mock, channel: Mock, extract_info: Mock, connect: bool, speak: bool
) -> None:
    def on_permissions_for(member: discord.Member) -> discord.Permissions:
        if member is interaction.guild.me:
            return discord.Permissions(connect=connect, speak=speak)
        return discord.Permissions.all()

    channel.permissions_for.side_effect = on_permissions_for
    await play(cog, interaction)

    assert_immediate_response(interaction, "I need Connect and Speak permissions in your voice channel.")
    extract_info.assert_not_called()
    channel.connect.assert_not_called()


@pytest.mark.parametrize(
    ("info", "message"),
    [
        ({"is_live": True}, "Live and upcoming streams aren't supported."),
        (None, "This video is unavailable."),
    ],
)
async def test_play_reports_video_rejection_without_logging_an_error(
    cog: PlaybackCog,
    interaction: Mock,
    extract_info: Mock,
    info: dict | None,
    message: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    extract_info.return_value = info

    await play(cog, interaction)

    assert_deferred_response(interaction, message)
    assert not any(record.levelno >= logging.ERROR for record in caplog.records)


async def test_play_reports_audio_extraction_failure(
    cog: PlaybackCog, interaction: Mock, extract_info: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    extract_info.side_effect = OSError()

    await play(cog, interaction)

    assert_deferred_response(interaction, "Failed to prepare audio.")
    assert_logged_error(caplog, AudioExtractionError)


async def test_play_reports_ffmpeg_startup_failure(
    cog: PlaybackCog, interaction: Mock, ffmpeg: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    ffmpeg.side_effect = subprocess.SubprocessError()

    await play(cog, interaction)

    assert_deferred_response(interaction, "Failed to prepare audio.")
    assert_logged_error(caplog, YouTubeAudioSourceError)


async def test_play_reports_voice_connection_failure(
    cog: PlaybackCog, interaction: Mock, channel: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    channel.connect.side_effect = TimeoutError()

    await play(cog, interaction)

    assert_deferred_response(interaction, "Failed to connect to the voice channel.")
    assert_logged_error(caplog, VoiceConnectionError)


async def test_play_reports_playback_start_failure(
    cog: PlaybackCog, interaction: Mock, channel: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    channel.connect.return_value.play.side_effect = discord.ClientException()

    await play(cog, interaction)

    assert_deferred_response(interaction, "Failed to start playback.")
    assert_logged_error(caplog, PlaybackStartError)


async def test_stop_rejects_missing_guild(cog: PlaybackCog, interaction: Mock, channel: Mock) -> None:
    interaction.guild = None
    client = channel.connect.return_value
    channel.guild.voice_client = client

    await stop(cog, interaction)

    assert_immediate_response(interaction, "Use this command in a server.")
    client.disconnect.assert_not_called()


async def test_stop_disconnects_even_when_member_is_outside_voice(cog: PlaybackCog, interaction: Mock) -> None:
    interaction.user.voice = None
    client = Mock(spec=discord.VoiceClient)
    interaction.guild.voice_client = client

    await stop(cog, interaction)

    client.disconnect.assert_awaited_once_with(force=True)
    assert_deferred_response(interaction, "Bye!")


async def test_stop_reports_nothing_playing_without_a_voice_client(cog: PlaybackCog, interaction: Mock) -> None:
    interaction.user.voice = None

    await stop(cog, interaction)

    assert_deferred_response(interaction, "Nothing is playing.")


async def test_stop_reports_disconnect_failure(
    cog: PlaybackCog, interaction: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    client = Mock(spec=discord.VoiceClient)
    interaction.guild.voice_client = client
    client.disconnect.side_effect = TimeoutError()

    await stop(cog, interaction)

    assert_deferred_response(interaction, "Failed to disconnect from the voice channel.")
    assert_logged_error(caplog, VoiceDisconnectionError)


async def test_stop_does_not_wait_for_play_reply(cog: PlaybackCog, interaction: Mock, channel: Mock) -> None:
    client = channel.connect.return_value
    replying = asyncio.Event()
    finish_reply = asyncio.Event()

    async def on_reply(*, content: str) -> None:
        replying.set()
        await finish_reply.wait()

    interaction.edit_original_response.side_effect = on_reply
    pending = asyncio.create_task(play(cog, interaction))
    try:
        await asyncio.wait_for(replying.wait(), timeout=1)
        client.play.assert_called_once()
        client.disconnect.assert_not_called()
        second = Mock(
            spec=discord.Interaction, guild=interaction.guild, response=Mock(spec=discord.InteractionResponse)
        )
        await asyncio.wait_for(stop(cog, second), timeout=1)
        client.disconnect.assert_awaited_once_with(force=True)
        assert_deferred_response(second, "Bye!")
    finally:
        finish_reply.set()
        await pending

    assert_deferred_response(interaction, NOW_PLAYING)
