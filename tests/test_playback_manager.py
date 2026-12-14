import asyncio
from collections.abc import AsyncGenerator, Callable
from concurrent.futures import Future
from contextlib import asynccontextmanager
from unittest.mock import ANY, AsyncMock, Mock, call

import discord
import pytest

from elton_johng.playback_manager import (
    PlaybackManager,
    PlaybackStartError,
    VoiceConnectionError,
    VoiceDisconnectionError,
)
from elton_johng.youtube_audio_source import YouTubeAudioSource, YouTubeAudioSourceError
from elton_johng.youtube_audio_stream import AudioExtractionError, VideoUnavailable, VideoUnsupported
from elton_johng.youtube_video_url import YouTubeVideoUrl

URL = YouTubeVideoUrl("https://youtu.be/abc_DEF-123")
OTHER_URL = YouTubeVideoUrl("https://youtu.be/12345678901")


@pytest.fixture
def manager() -> PlaybackManager:
    return PlaybackManager()


@pytest.fixture
def channel() -> Mock:
    return make_channel(Mock(spec=discord.Guild, voice_client=None))


def make_channel(guild: Mock) -> Mock:
    channel = Mock(spec=discord.VoiceChannel, guild=guild)
    client = Mock(spec=discord.VoiceClient, channel=channel, guild=guild, source=None)
    client.disconnected = asyncio.Event()

    async def on_connect() -> Mock:
        if guild.voice_client is not None:
            raise discord.ClientException("Already connected")
        client.disconnected.clear()
        guild.voice_client = client
        return client

    async def on_disconnect(*, force: bool = False) -> None:
        guild.voice_client = None
        client.source = None
        client.disconnected.set()

    def on_play(source: YouTubeAudioSource, *, after: Callable) -> None:
        if client.source is not None:
            raise discord.ClientException("Already playing")
        client.source = source

    def on_stop() -> None:
        client.source = None

    channel.connect.return_value = client
    channel.connect.side_effect = on_connect
    client.disconnect.side_effect = on_disconnect
    client.play.side_effect = on_play
    client.stop.side_effect = on_stop
    return channel


@pytest.fixture
def source() -> Mock:
    return Mock(spec=YouTubeAudioSource)


@pytest.fixture
def other_source() -> Mock:
    return Mock(spec=YouTubeAudioSource)


@pytest.fixture(autouse=True)
def from_url(monkeypatch: pytest.MonkeyPatch, source: Mock, other_source: Mock) -> AsyncMock:
    sources = {URL: source, OTHER_URL: other_source}
    factory = AsyncMock(side_effect=sources.__getitem__)
    monkeypatch.setattr(YouTubeAudioSource, "from_url", factory)
    return factory


@pytest.fixture
async def playing_client(manager: PlaybackManager, channel: Mock) -> Mock:
    await manager.play(channel, OTHER_URL)
    return channel.guild.voice_client


async def wait_for_completion(result: object) -> None:
    if isinstance(result, Future):
        await asyncio.wait_for(asyncio.wrap_future(result), timeout=1)
    else:
        await asyncio.sleep(0)


async def finish_playback(callback: Callable[[Exception | None], object], error: Exception | None = None) -> None:
    result = await asyncio.to_thread(callback, error)
    await wait_for_completion(result)


async def assert_disconnected(client: Mock) -> None:
    await asyncio.wait_for(client.disconnected.wait(), timeout=1)
    client.disconnect.assert_awaited_once_with(force=True)


@asynccontextmanager
async def pending_play(manager: PlaybackManager, channel: Mock, from_url: AsyncMock) -> AsyncGenerator[None]:
    started = asyncio.Event()
    release = asyncio.Event()
    source_for = from_url.side_effect

    async def on_prepare(url: YouTubeVideoUrl) -> Mock:
        started.set()
        await release.wait()
        return source_for(url)

    from_url.side_effect = on_prepare
    task = asyncio.create_task(manager.play(channel, URL))
    try:
        await asyncio.wait_for(started.wait(), timeout=1)
        from_url.side_effect = source_for
        yield
    finally:
        release.set()
        await task


async def test_play_connects_and_plays_requested_audio_when_ready(
    manager: PlaybackManager, channel: Mock, from_url: AsyncMock, source: Mock
) -> None:
    async with pending_play(manager, channel, from_url):
        channel.connect.assert_not_called()

    channel.connect.assert_awaited_once()
    channel.guild.voice_client.play.assert_called_once_with(source, after=ANY)
    source.cleanup.assert_not_called()


async def test_play_replaces_audio_in_same_channel_only_when_ready(
    manager: PlaybackManager, channel: Mock, from_url: AsyncMock, playing_client: Mock, source: Mock
) -> None:
    playing_client.play.reset_mock()
    async with pending_play(manager, channel, from_url):
        playing_client.stop.assert_not_called()
        playing_client.disconnect.assert_not_called()
        playing_client.play.assert_not_called()

    playing_client.stop.assert_called_once_with()
    playing_client.play.assert_called_once_with(source, after=ANY)
    playing_client.disconnect.assert_not_called()
    channel.connect.assert_awaited_once()


async def test_play_reconnects_to_requested_channel_only_when_ready(
    manager: PlaybackManager, channel: Mock, from_url: AsyncMock, playing_client: Mock, source: Mock
) -> None:
    target = make_channel(channel.guild)
    async with pending_play(manager, target, from_url):
        playing_client.stop.assert_not_called()
        playing_client.disconnect.assert_not_called()
        target.connect.assert_not_called()

    playing_client.disconnect.assert_awaited_once_with(force=True)
    target.connect.assert_awaited_once()
    target.connect.return_value.play.assert_called_once_with(source, after=ANY)


@pytest.mark.parametrize("move", [False, True], ids=["same_channel", "different_channel"])
async def test_play_ignores_completion_of_replaced_source(
    manager: PlaybackManager, channel: Mock, playing_client: Mock, move: bool
) -> None:
    on_old_playback_finished = playing_client.play.call_args.kwargs["after"]
    target = make_channel(channel.guild) if move else channel
    await manager.play(target, URL)
    current_client = target.connect.return_value

    await finish_playback(on_old_playback_finished)

    current_client.disconnect.assert_not_called()
    if move:
        playing_client.disconnect.assert_awaited_once_with(force=True)

    await finish_playback(current_client.play.call_args.kwargs["after"])
    await assert_disconnected(current_client)


@pytest.mark.parametrize(
    "error_type",
    [VideoUnsupported, VideoUnavailable, AudioExtractionError, YouTubeAudioSourceError, asyncio.CancelledError],
)
async def test_play_failed_preparation_preserves_playback(
    manager: PlaybackManager, channel: Mock, from_url: AsyncMock, playing_client: Mock, error_type: type[BaseException]
) -> None:
    from_url.side_effect = error_type
    target = make_channel(channel.guild)

    with pytest.raises(error_type):
        await manager.play(target, URL)

    playing_client.stop.assert_not_called()
    target.connect.assert_not_called()
    playing_client.disconnect.assert_not_called()
    playing_client.play.assert_called_once()
    await finish_playback(playing_client.play.call_args.kwargs["after"])
    await assert_disconnected(playing_client)


async def test_play_starts_concurrent_requests_in_request_order(
    manager: PlaybackManager, channel: Mock, from_url: AsyncMock, source: Mock, other_source: Mock
) -> None:
    async with pending_play(manager, channel, from_url):
        queued = asyncio.create_task(manager.play(channel, OTHER_URL))
        await asyncio.sleep(0)
        channel.connect.assert_not_called()

    await queued

    client = channel.guild.voice_client
    channel.connect.assert_awaited_once()
    assert client.play.call_args_list == [call(source, after=ANY), call(other_source, after=ANY)]
    client.stop.assert_called_once_with()
    assert client.source is other_source


async def test_stop_waits_for_pending_play(manager: PlaybackManager, channel: Mock, from_url: AsyncMock) -> None:
    async with pending_play(manager, channel, from_url):
        queued = asyncio.create_task(manager.stop(channel.guild))
        await asyncio.sleep(0)
        assert not queued.done()

    assert await queued is True
    channel.connect.return_value.disconnect.assert_awaited_once_with(force=True)


async def test_stop_disconnects_once_even_when_playback_finishes(
    manager: PlaybackManager, channel: Mock, playing_client: Mock
) -> None:
    assert await manager.stop(channel.guild) is True
    await finish_playback(playing_client.play.call_args.kwargs["after"])

    playing_client.disconnect.assert_awaited_once_with(force=True)
    assert await manager.stop(channel.guild) is False


async def test_stop_returns_false_without_voice_client(manager: PlaybackManager, channel: Mock) -> None:
    assert await manager.stop(channel.guild) is False


async def test_stop_returns_false_when_discord_already_disconnected(
    manager: PlaybackManager, channel: Mock, playing_client: Mock
) -> None:
    channel.guild.voice_client = None

    assert await manager.stop(channel.guild) is False
    playing_client.disconnect.assert_not_called()


async def test_stop_disconnects_registered_client_without_session(manager: PlaybackManager, channel: Mock) -> None:
    client = await channel.connect()

    assert await manager.stop(channel.guild) is True
    client.disconnect.assert_awaited_once_with(force=True)


async def test_stop_allows_retry_after_disconnect_failure(
    manager: PlaybackManager, channel: Mock, playing_client: Mock
) -> None:
    disconnect = playing_client.disconnect
    original = disconnect.side_effect
    disconnect.side_effect = TimeoutError()
    with pytest.raises(VoiceDisconnectionError):
        await manager.stop(channel.guild)

    await finish_playback(playing_client.play.call_args.kwargs["after"])
    disconnect.assert_awaited_once_with(force=True)

    disconnect.side_effect = original
    assert await manager.stop(channel.guild) is True
    assert disconnect.await_args_list == [call(force=True), call(force=True)]


async def test_play_keeps_connection_when_previous_audio_ends_during_replacement(
    manager: PlaybackManager, channel: Mock, from_url: AsyncMock, playing_client: Mock, source: Mock
) -> None:
    on_playback_finished = playing_client.play.call_args.kwargs["after"]
    async with pending_play(manager, channel, from_url):
        finished = await asyncio.to_thread(on_playback_finished, None)

    await wait_for_completion(finished)

    playing_client.disconnect.assert_not_called()
    channel.connect.assert_awaited_once()
    assert playing_client.source is source


@pytest.mark.parametrize("replaced", [False, True], ids=["removed", "replaced"])
async def test_play_ignores_completion_after_voice_client_is_unregistered(
    channel: Mock, playing_client: Mock, replaced: bool
) -> None:
    replacement = Mock(spec=discord.VoiceClient) if replaced else None
    channel.guild.voice_client = replacement

    await finish_playback(playing_client.play.call_args.kwargs["after"])

    playing_client.disconnect.assert_not_called()
    if replacement is not None:
        replacement.disconnect.assert_not_called()


@pytest.mark.parametrize("error", [None, RuntimeError()], ids=["end_of_audio", "player_error"])
async def test_play_disconnects_when_active_playback_ends(playing_client: Mock, error: Exception | None) -> None:
    await finish_playback(playing_client.play.call_args.kwargs["after"], error)

    await assert_disconnected(playing_client)


@pytest.mark.parametrize("registered", [False, True], ids=["before_registration", "after_registration"])
async def test_play_connection_failure_releases_source_and_any_registered_client(
    manager: PlaybackManager, channel: Mock, source: Mock, registered: bool
) -> None:
    client = channel.connect.return_value

    async def on_connect() -> None:
        if registered:
            channel.guild.voice_client = client
        raise TimeoutError()

    channel.connect.side_effect = on_connect
    with pytest.raises(VoiceConnectionError):
        await manager.play(channel, URL)

    channel.connect.assert_awaited_once()
    client.play.assert_not_called()
    source.cleanup.assert_called_once_with()
    if registered:
        client.disconnect.assert_awaited_once_with(force=True)
    else:
        client.disconnect.assert_not_called()


async def test_play_retries_failed_disconnect_during_cleanup_without_joining_new_channel(
    manager: PlaybackManager, channel: Mock, source: Mock, playing_client: Mock
) -> None:
    target = make_channel(channel.guild)
    playing_client.disconnect.side_effect = [TimeoutError(), None]

    with pytest.raises(VoiceConnectionError):
        await manager.play(target, URL)

    assert playing_client.disconnect.await_args_list == [call(force=True), call(force=True)]
    target.connect.assert_not_called()
    source.cleanup.assert_called_once_with()


async def test_play_wrong_channel_disconnects_and_cleans_up_source(
    manager: PlaybackManager, channel: Mock, source: Mock
) -> None:
    client = channel.connect.return_value
    client.channel = make_channel(channel.guild)

    with pytest.raises(VoiceConnectionError):
        await manager.play(channel, URL)

    client.play.assert_not_called()
    client.disconnect.assert_awaited_once_with(force=True)
    source.cleanup.assert_called_once_with()


@pytest.mark.parametrize("cleanup_fails", [False, True], ids=["cleanup_succeeds", "cleanup_fails"])
async def test_play_start_failure_disconnects_and_cleans_up_source(
    manager: PlaybackManager, channel: Mock, source: Mock, cleanup_fails: bool
) -> None:
    client = channel.connect.return_value
    client.play.side_effect = discord.ClientException("playback failed")
    if cleanup_fails:
        client.disconnect.side_effect = TimeoutError()
        source.cleanup.side_effect = OSError()

    with pytest.raises(PlaybackStartError):
        await manager.play(channel, URL)

    client.play.assert_called_once_with(source, after=ANY)
    client.disconnect.assert_awaited_once_with(force=True)
    source.cleanup.assert_called_once_with()


async def test_play_cancelled_reconnect_releases_client_and_source(
    manager: PlaybackManager, channel: Mock, source: Mock, playing_client: Mock
) -> None:
    target = make_channel(channel.guild)
    target.connect.side_effect = asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await manager.play(target, URL)

    playing_client.disconnect.assert_awaited_once_with(force=True)
    source.cleanup.assert_called_once_with()
    assert await manager.stop(channel.guild) is False
