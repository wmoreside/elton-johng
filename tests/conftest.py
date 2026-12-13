import shutil
import subprocess

import pytest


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
