import discord
from discord.abc import Snowflake
from discord.ext import commands

from elton_johng.playback_cog import PlaybackCog


class EltonJohng(commands.Bot):
    def __init__(self, guild: Snowflake) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned,
            help_command=None,
            intents=discord.Intents(guilds=True, voice_states=True),
        )
        self.guild = guild

    async def setup_hook(self) -> None:
        await self.add_cog(PlaybackCog(), guild=self.guild)
        await self.tree.sync(guild=self.guild)
