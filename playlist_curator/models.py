from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class Track:
    video_id: str
    title: str
    artist: str
    album: str = ""
    genre: str = "Lainnya"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Track":
        return cls(**payload)


@dataclass
class PlaylistSource:
    playlist_id: str
    title: str
    count: int | None = None

