import pytest

from elton_johng.youtube_video_url import InvalidYouTubeUrl, YouTubeVideoUrl

CANONICAL_URL = "https://www.youtube.com/watch?v=abc_DEF-123"


@pytest.mark.parametrize(
    "url",
    [
        CANONICAL_URL,
        "http://youtube.com/watch?list=PL123&v=abc_DEF-123&t=30",
        "https://music.youtube.com/watch?v=abc_DEF-123&list=RD123",
        "https://youtu.be/abc_DEF-123?si=abc",
        "https://www.youtube.com/shorts/abc_DEF-123",
        "https://youtube.com/live/abc_DEF-123",
        "https://m.youtube.com/watch?v=abc_DEF-123",
        "https://YOUTU.BE/abc_DEF-123/#t=30",
        "https://YouTube.com/watch/?v=abc%5FDEF-123",
    ],
)
def test_youtube_video_url_canonicalizes_single_video_links(url: str) -> None:
    video = YouTubeVideoUrl(url)

    assert video.value == CANONICAL_URL
    assert str(video) == CANONICAL_URL


def test_youtube_video_url_preserves_video_id_case() -> None:
    video = YouTubeVideoUrl("https://youtu.be/ABC_def-123")

    assert video.value == "https://www.youtube.com/watch?v=ABC_def-123"
    assert str(video) == "https://www.youtube.com/watch?v=ABC_def-123"


@pytest.mark.parametrize(
    "url",
    [
        "a song to play",
        "ytsearch:abc_DEF-123",
        "abc_DEF-123",
        "ftp://youtube.com/watch?v=abc_DEF-123",
        "//youtube.com/watch?v=abc_DEF-123",
        "https://[",
        "https://youtube.com.evil.example/watch?v=abc_DEF-123",
        "https://user:password@youtube.com/watch?v=abc_DEF-123",
        "https://youtube.com:443/watch?v=abc_DEF-123",
        "https://youtube.com/watch?v=abc_DEF-123&v=abc_DEF-123",
        "https://youtube.com/watch?v=abc_DEF-123&v=",
        "https://youtube.com/watch?v=",
        "https://youtube.com/watch?v=abc_DEF-1234",
        "https://youtube.com/watch?v=abc.DEF-123",
        "https://youtu.be/abc",
        "https://youtube.com/shorts/abc_DEF-123/other",
        "https://www.youtube.com/playlist?list=PL123",
        "https://youtube.com/watch?list=PL123",
    ],
)
def test_youtube_video_url_rejects_invalid_links(url: str) -> None:
    with pytest.raises(InvalidYouTubeUrl):
        YouTubeVideoUrl(url)


@pytest.mark.parametrize("character", [" ", "\n", "\t", "\x00", "\x7f", "\\"])
def test_youtube_video_url_rejects_invalid_characters_outside_video_id(character: str) -> None:
    with pytest.raises(InvalidYouTubeUrl):
        YouTubeVideoUrl(f"https://youtube.com/watch?v=abc_DEF-123&t=3{character}0")
