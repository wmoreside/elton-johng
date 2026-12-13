import shutil
import subprocess
from unittest.mock import MagicMock, Mock

import discord
import pytest

from elton_johng import youtube_audio_stream


@pytest.fixture
def runtimes(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes | Exception]:
    """Provide ffmpeg and ffprobe, plus any JS runtimes supplied by the test."""
    versions: dict[str, bytes | Exception] = {}

    def on_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        command, flag = args
        assert flag == "--version"
        if command not in versions:
            raise FileNotFoundError(command)
        output = versions[command]
        if isinstance(output, Exception):
            raise output
        return subprocess.CompletedProcess(args, 0, stdout=output)

    monkeypatch.setattr(subprocess, "run", on_run)
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    return versions


@pytest.fixture
def youtube(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    youtube = MagicMock()
    youtube.return_value.__enter__.return_value = youtube.return_value
    monkeypatch.setattr(youtube_audio_stream, "YoutubeDL", youtube)
    return youtube


@pytest.fixture
def extract_info(youtube: MagicMock) -> Mock:
    extract = youtube.return_value.extract_info
    extract.return_value = {"url": "https://media.example/stream?signature=secret"}
    return extract


@pytest.fixture
def ffmpeg(monkeypatch: pytest.MonkeyPatch) -> Mock:
    spawn = Mock()
    spawn.return_value.poll.return_value = 0
    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setattr(discord.FFmpegOpusAudio, "read", Mock(side_effect=[b"audio", b""]))
    return spawn
