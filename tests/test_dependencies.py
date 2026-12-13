import shutil
import subprocess

import pytest

from elton_johng.dependencies import MissingDependenciesError, check_dependencies


@pytest.mark.parametrize(
    ("command", "version"),
    [
        ("deno", b"deno 2.3.0 (stable, release, x86_64-unknown-linux-gnu)\nv8 13.5.0\n"),
        ("deno", b"deno 2.10.0"),
        ("deno", b"deno 3.0.0"),
        ("node", b"v22.0.0\n"),
        ("node", b"v23.1.0\n"),
    ],
)
def test_check_dependencies_accepts_supported_runtime(
    runtimes: dict[str, bytes | Exception], command: str, version: bytes
) -> None:
    runtimes[command] = version

    check_dependencies()


@pytest.mark.parametrize(
    "deno",
    [
        b"deno 2.2.9",
        b"unrecognized output",
        subprocess.TimeoutExpired(["deno", "--version"], 5),
        subprocess.CalledProcessError(1, ["deno", "--version"]),
    ],
    ids=["outdated", "malformed_version", "timeout", "nonzero_exit"],
)
def test_check_dependencies_accepts_node_when_deno_is_unusable(
    runtimes: dict[str, bytes | Exception], deno: bytes | Exception
) -> None:
    runtimes.update(deno=deno, node=b"v22.0.0")

    check_dependencies()


@pytest.mark.parametrize(
    "versions",
    [
        {},
        {"deno": b"deno 2.2.9", "node": b"v21.9.0"},
        {"deno": b"unrecognized output"},
        {"node": b"v22"},
        {"deno": subprocess.TimeoutExpired(["deno", "--version"], 5)},
        {"node": subprocess.CalledProcessError(1, ["node", "--version"])},
    ],
    ids=["missing", "outdated", "unknown_output", "incomplete_version", "timeout", "nonzero_exit"],
)
def test_check_dependencies_raises_when_no_runtime_is_supported(
    runtimes: dict[str, bytes | Exception], versions: dict[str, bytes | Exception]
) -> None:
    runtimes.update(versions)

    with pytest.raises(MissingDependenciesError):
        check_dependencies()


@pytest.mark.parametrize("missing", ["ffmpeg", "ffprobe"])
def test_check_dependencies_rejects_missing_executable(
    monkeypatch: pytest.MonkeyPatch, runtimes: dict[str, bytes | Exception], missing: str
) -> None:
    runtimes["deno"] = b"deno 2.3.0"
    monkeypatch.setattr(shutil, "which", lambda name: None if name == missing else f"/bin/{name}")

    with pytest.raises(MissingDependenciesError):
        check_dependencies()
