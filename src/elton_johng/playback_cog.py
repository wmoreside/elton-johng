import logging

import discord
from discord import app_commands
from discord.ext import commands

from elton_johng.playback_manager import (
    PlaybackManager,
    PlaybackStartError,
    VoiceConnectionError,
    VoiceDisconnectionError,
)
from elton_johng.youtube_audio_source import YouTubeAudioSourceError
from elton_johng.youtube_audio_stream import VideoUnavailable, VideoUnsupported, YouTubeAudioStreamError
from elton_johng.youtube_video_url import InvalidYouTubeUrl, YouTubeVideoUrl

_logger = logging.getLogger(__name__)


class PlaybackCog(commands.Cog):
    def __init__(self, manager: PlaybackManager) -> None:
        self._manager = manager

    @app_commands.command(description="Play audio from a YouTube link.")
    @app_commands.describe(url="A YouTube link.")
    @app_commands.guild_only()
    async def play(self, interaction: discord.Interaction, url: str) -> None:
        voice_channel = _get_voice_channel(interaction.user)
        if voice_channel is None:
            await interaction.response.send_message("Join a voice channel first.")
            return

        if isinstance(voice_channel, discord.StageChannel):
            await interaction.response.send_message("Stage channels aren't supported. Join a regular voice channel.")
            return

        permissions = voice_channel.permissions_for(voice_channel.guild.me)
        if not permissions.connect or not permissions.speak:
            await interaction.response.send_message("I need Connect and Speak permissions in your voice channel.")
            return

        try:
            video_url = YouTubeVideoUrl(url)
        except InvalidYouTubeUrl:
            await interaction.response.send_message("Please provide a valid YouTube video link.")
            return

        await interaction.response.defer()

        try:
            await self._manager.play(voice_channel, video_url)
        except VideoUnsupported:
            message = "Live and upcoming streams aren't supported."
        except VideoUnavailable:
            message = "This video is unavailable."
        except YouTubeAudioStreamError, YouTubeAudioSourceError:
            _logger.exception("Failed to prepare audio")
            message = "Failed to prepare audio."
        except VoiceConnectionError:
            _logger.exception("Failed to connect to the voice channel")
            message = "Failed to connect to the voice channel."
        except PlaybackStartError:
            _logger.exception("Failed to start playback")
            message = "Failed to start playback."
        else:
            message = f"Now playing: {video_url}"

        await interaction.edit_original_response(content=message)

    @app_commands.command(description="Stop playing and disconnect.")
    @app_commands.guild_only()
    async def stop(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("Use this command in a server.")
            return

        await interaction.response.defer()

        try:
            stopped = await self._manager.stop(guild)
        except VoiceDisconnectionError:
            _logger.exception("Failed to disconnect from the voice channel")
            message = "Failed to disconnect from the voice channel."
        else:
            message = "Bye!" if stopped else "Nothing is playing."

        await interaction.edit_original_response(content=message)


def _get_voice_channel(user: discord.Member | discord.User) -> discord.VoiceChannel | discord.StageChannel | None:
    voice = user.voice if isinstance(user, discord.Member) else None
    return voice.channel if voice is not None else None
