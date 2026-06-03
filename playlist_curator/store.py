import json
import uuid
from pathlib import Path


class DraftStore:
    def __init__(self, draft_dir: Path):
        self.draft_dir = draft_dir

    def create(self, source_title: str, tracks: list[dict], classification_note: str) -> str:
        draft_id = uuid.uuid4().hex
        payload = {
            "id": draft_id,
            "source_title": source_title,
            "classification_note": classification_note,
            "tracks": tracks,
        }
        self._path(draft_id).write_text(
            json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8"
        )
        return draft_id

    def read(self, draft_id: str) -> dict:
        path = self._path(draft_id)
        if not path.exists():
            raise FileNotFoundError("Draft tidak ditemukan.")
        return json.loads(path.read_text(encoding="utf-8"))

    def _path(self, draft_id: str) -> Path:
        if not draft_id.isalnum():
            raise ValueError("ID draft tidak valid.")
        return self.draft_dir / f"{draft_id}.json"

