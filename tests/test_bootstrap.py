import pytest

from backend import bootstrap


def test_initialize_database_uses_local_database(monkeypatch):
    calls = []
    monkeypatch.setattr(bootstrap, "SEARCH_SNAPSHOT_DIR", None)
    monkeypatch.setattr(bootstrap, "init_db", lambda: calls.append("init"))

    bootstrap.initialize_database()

    assert calls == ["init"]


def test_snapshot_mode_does_not_initialize(monkeypatch):
    monkeypatch.setattr(bootstrap, "SEARCH_SNAPSHOT_DIR", "/snapshot")
    monkeypatch.setattr(
        bootstrap, "init_db",
        lambda: pytest.fail("Snapshot mode must not initialize the database"),
    )
    bootstrap.initialize_database()


def test_torch_encoder_uses_extracted_adapter(monkeypatch):
    from backend.encoders import torch_encoder

    model, processor = object(), object()
    monkeypatch.setattr(bootstrap, "load_clip_model", lambda: (model, processor))

    encoder = bootstrap.load_encoder("torch")

    assert encoder.model is model
    assert encoder.processor is processor
    assert encoder.get_text_embedding is torch_encoder.get_text_embedding
    assert encoder.get_image_embedding is torch_encoder.get_image_embedding
