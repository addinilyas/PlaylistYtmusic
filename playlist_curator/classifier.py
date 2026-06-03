import json
from collections.abc import Iterable

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

from .models import Track


class ClassifiedTrack(BaseModel):
    video_id: str
    genre: str = Field(description="Genre utama yang ringkas, misalnya Pop atau Electronic.")


class ClassificationResponse(BaseModel):
    tracks: list[ClassifiedTrack]


class GenreClassifier:
    MANUAL_GENRE = "Perlu Ditinjau"

    def __init__(
        self, api_key: str, model: str, fallback_models: list[str] | None = None, batch_size: int = 100
    ):
        self.api_key = api_key
        self.models = list(dict.fromkeys([model, *(fallback_models or [])]))
        self.batch_size = max(1, batch_size)

    def classify(self, tracks: list[Track]) -> tuple[list[Track], str]:
        if not self.api_key:
            self._mark_for_manual_review(tracks)
            return (
                tracks,
                "GEMINI_API_KEY belum diatur. Semua lagu ditempatkan pada kategori review manual.",
            )

        client = genai.Client(api_key=self.api_key)
        available_models = self.models.copy()
        used_models = set()
        manual_count = 0

        for batch in self._chunks(tracks, self.batch_size):
            for model in available_models.copy():
                try:
                    self._classify_batch(client, batch, model)
                    used_models.add(model)
                    break
                except errors.APIError as exc:
                    if not self._is_quota_error(exc):
                        raise
                    available_models.remove(model)
            else:
                self._mark_for_manual_review(batch)
                manual_count += len(batch)
                continue

            if not available_models:
                continue

        if manual_count:
            return (
                tracks,
                "Kuota atau rate limit Gemini sedang tidak tersedia. "
                f"{manual_count} lagu masuk kategori {self.MANUAL_GENRE} agar proses tetap bisa "
                "dilanjutkan secara manual atau dicoba ulang setelah kuota tersedia.",
            )

        used_text = ", ".join(model for model in self.models if model in used_models)
        if len(used_models) > 1 or (used_models and self.models[0] not in used_models):
            return (
                tracks,
                f"Model utama mencapai batas kuota; genre berhasil disarankan memakai {used_text}. "
                "Periksa nama playlist sebelum membuatnya.",
            )
        return tracks, "Genre disarankan oleh Gemini. Periksa nama playlist sebelum membuatnya."

    def _classify_batch(self, client: genai.Client, tracks: list[Track], model: str) -> None:
        songs = [
            {
                "video_id": track.video_id,
                "title": track.title,
                "artist": track.artist,
                "album": track.album,
            }
            for track in tracks
        ]
        prompt = (
            "Kelompokkan setiap lagu ke satu genre musik utama yang mudah dipahami. "
            "Gunakan genre konsisten dan tidak terlalu spesifik; batasi ragam label bila "
            "lagunya mirip. Jangan mengubah video_id dan kembalikan semua lagu. Data lagu:\n"
            + json.dumps(songs, ensure_ascii=False)
        )
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ClassificationResponse,
                temperature=0.2,
            ),
        )
        parsed = response.parsed
        if not isinstance(parsed, ClassificationResponse):
            parsed = ClassificationResponse.model_validate_json(response.text)
        genres = {item.video_id: self._clean_genre(item.genre) for item in parsed.tracks}
        for track in tracks:
            track.genre = genres.get(track.video_id, "Lainnya")

    @staticmethod
    def _chunks(items: list[Track], size: int) -> Iterable[list[Track]]:
        for start in range(0, len(items), size):
            yield items[start : start + size]

    @staticmethod
    def _clean_genre(genre: str) -> str:
        cleaned = genre.strip().title()[:50]
        return cleaned or "Lainnya"

    @classmethod
    def _mark_for_manual_review(cls, tracks: list[Track]) -> None:
        for track in tracks:
            track.genre = cls.MANUAL_GENRE

    @staticmethod
    def _is_quota_error(exc: errors.APIError) -> bool:
        return exc.code == 429 or exc.status == "RESOURCE_EXHAUSTED"
