from dataclasses import dataclass

import discord

from elton_johng.youtube_audio_source import YouTubeAudioSource


@dataclass(frozen=True)
class PlaybackSession:
    voice_client: discord.VoiceClient
    audio_source: YouTubeAudioSource
