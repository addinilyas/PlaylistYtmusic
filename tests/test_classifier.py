from types import SimpleNamespace

from google.genai import errors

from playlist_curator.classifier import ClassificationResponse, ClassifiedTrack, GenreClassifier
from playlist_curator.models import Track


def quota_error():
    return errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "quota exhausted",
                "status": "RESOURCE_EXHAUSTED",
            }
        },
    )


def test_quota_on_primary_model_uses_fallback_model(monkeypatch):
    calls = []

    class Models:
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-primary":
                raise quota_error()
            return SimpleNamespace(
                parsed=ClassificationResponse(
                    tracks=[ClassifiedTrack(video_id="one", genre="Electronic")]
                )
            )

    monkeypatch.setattr(
        "playlist_curator.classifier.genai.Client",
        lambda api_key: SimpleNamespace(models=Models()),
    )
    classifier = GenreClassifier("key", "gemini-primary", ["gemini-fallback"])

    tracks, note = classifier.classify([Track("one", "Judul", "Artis")])

    assert calls == ["gemini-primary", "gemini-fallback"]
    assert tracks[0].genre == "Electronic"
    assert "gemini-fallback" in note


def test_all_models_over_quota_continue_with_manual_review(monkeypatch):
    calls = []

    class Models:
        def generate_content(self, model, contents, config):
            calls.append(model)
            raise quota_error()

    monkeypatch.setattr(
        "playlist_curator.classifier.genai.Client",
        lambda api_key: SimpleNamespace(models=Models()),
    )
    classifier = GenreClassifier("key", "gemini-primary", ["gemini-fallback"])

    tracks, note = classifier.classify([Track("one", "Judul", "Artis")])

    assert calls == ["gemini-primary", "gemini-fallback"]
    assert tracks[0].genre == "Perlu Ditinjau"
    assert "Kuota atau rate limit Gemini" in note


def test_batch_size_limits_requests_for_fifty_track_playlist(monkeypatch):
    requests = []

    class Models:
        def generate_content(self, model, contents, config):
            requests.append(model)
            return SimpleNamespace(
                parsed=ClassificationResponse(
                    tracks=[
                        ClassifiedTrack(video_id=f"track-{number}", genre="Pop")
                        for number in range(50)
                    ]
                )
            )

    monkeypatch.setattr(
        "playlist_curator.classifier.genai.Client",
        lambda api_key: SimpleNamespace(models=Models()),
    )
    tracks = [Track(f"track-{number}", f"Judul {number}", "Artis") for number in range(50)]

    GenreClassifier("key", "gemini-primary", batch_size=100).classify(tracks)

    assert requests == ["gemini-primary"]
    assert {track.genre for track in tracks} == {"Pop"}
