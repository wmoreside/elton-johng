import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
    }
)

_VIDEO_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{11}")
_INVALID_URL_CHARACTERS = re.compile(r"[\s\x00-\x1f\x7f\\]")


class InvalidYouTubeUrl(ValueError):
    pass


@dataclass(frozen=True)
class YouTubeVideoUrl:
    value: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _canonicalize_url(self.value))

    def __str__(self) -> str:
        return self.value


def _canonicalize_url(url: str) -> str:
    video_id = _extract_video_id(url)

    if not _VIDEO_ID_PATTERN.fullmatch(video_id):
        raise InvalidYouTubeUrl("Invalid YouTube video ID")

    return f"https://www.youtube.com/watch?v={video_id}"


def _extract_video_id(url: str) -> str:
    if _INVALID_URL_CHARACTERS.search(url):
        raise InvalidYouTubeUrl("URL contains invalid characters")

    try:
        parsed = urlsplit(url)
    except ValueError as exc:
        raise InvalidYouTubeUrl("Malformed URL") from exc

    if parsed.scheme not in {"http", "https"}:
        raise InvalidYouTubeUrl("Expected an HTTP(S) URL")

    host = parsed.netloc.lower()
    path = parsed.path.removesuffix("/")

    if host == "youtu.be":
        return path.removeprefix("/")

    if host not in _YOUTUBE_HOSTS:
        raise InvalidYouTubeUrl("Expected a YouTube host")

    if path == "/watch":
        video_ids = parse_qs(parsed.query, keep_blank_values=True).get("v", [])

        if len(video_ids) == 1:
            return video_ids[0]

    if path.startswith(("/shorts/", "/live/")):
        return path.split("/", maxsplit=2)[2]

    raise InvalidYouTubeUrl("Expected a single video link")
