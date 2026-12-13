import pytest

from elton_johng.config import Config, ConfigError


@pytest.fixture(autouse=True)
def valid_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "secret-test-token")
    monkeypatch.setenv("GUILD_ID", "123456789012345678")


@pytest.mark.parametrize("guild_id", [1, 123456789012345678, 2**64 - 1])
def test_from_env_loads_token_and_guild(monkeypatch: pytest.MonkeyPatch, guild_id: int) -> None:
    monkeypatch.setenv("GUILD_ID", str(guild_id))

    config = Config.from_env()

    assert config.bot_token == "secret-test-token"
    assert config.guild.id == guild_id


def test_repr_omits_bot_token() -> None:
    config = Config.from_env()

    assert "secret-test-token" not in repr(config)


@pytest.mark.parametrize("name", ["BOT_TOKEN", "GUILD_ID"])
@pytest.mark.parametrize("value", [None, ""])
def test_from_env_rejects_missing_or_empty_values(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)

    with pytest.raises(ConfigError):
        Config.from_env()


@pytest.mark.parametrize("guild_id", ["invalid", "-1", "0", str(2**64)])
def test_from_env_rejects_invalid_guild_ids(monkeypatch: pytest.MonkeyPatch, guild_id: str) -> None:
    monkeypatch.setenv("GUILD_ID", guild_id)

    with pytest.raises(ConfigError):
        Config.from_env()
