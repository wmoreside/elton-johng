import re
import shutil
import subprocess


class MissingDependenciesError(Exception):
    pass


def check_dependencies() -> None:
    missing_dependencies = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]

    if not _has_supported_js_runtime():
        missing_dependencies.append("Deno >= 2.3 or Node.js >= 22")

    if missing_dependencies:
        raise MissingDependenciesError(f"Missing {', '.join(missing_dependencies)}")


def _has_supported_js_runtime() -> bool:
    return _has_minimum_version("deno", (2, 3)) or _has_minimum_version("node", (22, 0))


def _has_minimum_version(command: str, minimum_version: tuple[int, int]) -> bool:
    try:
        result = subprocess.run([command, "--version"], capture_output=True, timeout=5, check=True)
    except OSError, subprocess.SubprocessError:
        return False

    # deno prints "deno 2.3.0 ...", node prints "v22.0.0".
    match = re.match(rb"(?:deno |v)(\d+)\.(\d+)\.", result.stdout)
    return bool(match and (int(match[1]), int(match[2])) >= minimum_version)
