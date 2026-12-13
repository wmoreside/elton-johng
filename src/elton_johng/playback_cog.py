import discord
from discord import app_commands
from discord.ext import commands


class PlaybackCog(commands.Cog):
    def __init__(self) -> None:
        pass

    @app_commands.command(description="Play audio from a YouTube link.")
    @app_commands.describe(url="A YouTube link.")
    @app_commands.guild_only()
    async def play(self, interaction: discord.Interaction, url: str) -> None:
        await interaction.response.send_message(f"Received: /play {url}")

    @app_commands.command(description="Stop playing and disconnect.")
    @app_commands.guild_only()
    async def stop(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("Received: /stop")
