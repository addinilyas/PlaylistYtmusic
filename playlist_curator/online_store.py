import uuid

from .database import Database, Jsonb


class PostgresDraftStore:
    def __init__(self, database: Database, user_id: str):
        self.database = database
        self.user_id = user_id

    def create(self, source_title: str, tracks: list[dict], classification_note: str) -> str:
        draft_id = str(uuid.uuid4())
        with self.database.connect() as conn:
            conn.execute(
                """
                insert into public.drafts (id, user_id, source_title, classification_note, tracks)
                values (%s, %s, %s, %s, %s)
                """,
                (draft_id, self.user_id, source_title, classification_note, Jsonb(tracks)),
            )
            conn.commit()
        return draft_id

    def read(self, draft_id: str) -> dict:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                select id, source_title, classification_note, tracks
                from public.drafts
                where id = %s and user_id = %s
                """,
                (draft_id, self.user_id),
            ).fetchone()
        if not row:
            raise FileNotFoundError("Draft tidak ditemukan.")
        return {
            "id": str(row["id"]),
            "source_title": row["source_title"],
            "classification_note": row.get("classification_note") or "",
            "tracks": row["tracks"],
        }
