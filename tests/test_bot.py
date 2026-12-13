from unittest.mock import AsyncMock

import discord
import pytest
from discord import app_commands
from discord.abc import Snowflake

from elton_johng.bot import EltonJohng


def test_elton_johng_requests_guild_and_voice_state_intents() -> None:
    bot = EltonJohng(discord.Object(123))

    assert bot.intents == discord.Intents(guilds=True, voice_states=True)


async def test_setup_hook_syncs_play_and_stop_only_to_configured_guild(monkeypatch: pytest.MonkeyPatch) -> None:
    guild = discord.Object(123)
    bot = EltonJohng(guild)

    async def on_sync(*, guild: Snowflake) -> None:
        commands = {command.name: command for command in bot.tree.get_commands(guild=guild)}
        assert commands.keys() == {"play", "stop"}
        play = commands["play"]
        stop = commands["stop"]
        assert isinstance(play, app_commands.Command)
        assert isinstance(stop, app_commands.Command)
        assert play.guild_only and stop.guild_only
        (url,) = play.parameters
        assert url.display_name == "url"
        assert url.type is discord.AppCommandOptionType.string
        assert url.required
        assert stop.parameters == []

    sync = AsyncMock(side_effect=on_sync)
    monkeypatch.setattr(bot.tree, "sync", sync)

    await bot.setup_hook()

    sync.assert_awaited_once_with(guild=guild)
    assert bot.tree.get_commands() == []
