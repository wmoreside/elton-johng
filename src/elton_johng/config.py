import os
from dataclasses import dataclass, field
from typing import Self

import discord
from discord.abc import Snowflake


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    bot_token: str = field(repr=False)
    guild: Snowflake

    @classmethod
    def from_env(cls) -> Self:
        bot_token = os.getenv("BOT_TOKEN")
        if not bot_token:
            raise ConfigError("Missing BOT_TOKEN")

        guild_id = os.getenv("GUILD_ID")
        if not guild_id:
            raise ConfigError("Missing GUILD_ID")

        try:
            guild = discord.Object(guild_id)
        except TypeError as exc:
            raise ConfigError("GUILD_ID must be a valid 64-bit Discord ID") from exc

        if not 0 < guild.id < 2**64:
            raise ConfigError("GUILD_ID must be a valid 64-bit Discord ID")

        return cls(bot_token, guild)
