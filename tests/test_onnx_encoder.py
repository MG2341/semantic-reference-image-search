import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import numpy as np
import onnxruntime as ort
import pytest
from PIL import Image

from backend.encoders import onnx_encoder
from backend.encoders.onnx_encoder import OnnxModel, OnnxProcessor, load_onnx_encoder
from backend.search.search_snapshot import check_model_matches_snapshot


def _write_manifest(directory, name="openai/clip-vit-base-patch32", revision="main"):
    (directory / "manifest.json").write_text(
        json.dumps({"model_name": name, "model_revision": revision}), encoding="utf-8"
    )


def test_loader_rejects_model_that_does_not_match_configuration(tmp_path):
    _write_manifest(tmp_path, name="other/model")

    with pytest.raises(RuntimeError, match="does not match"):
        load_onnx_encoder(tmp_path, "openai/clip-vit-base-patch32", "main")


def test_loader_defers_sessions_and_respects_text_model_override(tmp_path, monkeypatch):
    _write_manifest(tmp_path)
    (tmp_path / "custom.onnx").touch()
    session = Mock(spec=ort.InferenceSession)
    create_session = Mock(return_value=session)
    monkeypatch.setattr(onnx_encoder, "_create_session", create_session)
    monkeypatch.setattr(onnx_encoder, "OnnxProcessor", lambda directory: object())

    model, _ = load_onnx_encoder(
        tmp_path, "openai/clip-vit-base-patch32", "main", text_model="custom.onnx"
    )
    create_session.assert_not_called()
    model.warmup_text()
    create_session.assert_called_once_with(tmp_path / "custom.onnx")


def test_loader_rejects_missing_text_model(tmp_path, monkeypatch):
    _write_manifest(tmp_path)
    monkeypatch.setattr(onnx_encoder, "OnnxProcessor", lambda directory: object())
    with pytest.raises(FileNotFoundError, match="text_model.onnx"):
        load_onnx_encoder(tmp_path, "openai/clip-vit-base-patch32", "main")


def test_encoder_manifest_must_match_snapshot_manifest(tmp_path):
    _write_manifest(tmp_path, revision="abc")

    check_model_matches_snapshot(tmp_path, {"model_name": "openai/clip-vit-base-patch32", "model_revision": "abc"})
    with pytest.raises(RuntimeError, match="model_revision"):
        check_model_matches_snapshot(
            tmp_path, {"model_name": "openai/clip-vit-base-patch32", "model_revision": "main"}
        )


def test_preprocess_image_resizes_crops_and_normalizes():
    processor = object.__new__(OnnxProcessor)
    processor.shortest_edge = 4
    processor.crop_size = 4
    processor.mean = np.asarray([0.5, 0.5, 0.5], dtype=np.float32)[:, None, None]
    processor.std = np.asarray([0.25, 0.25, 0.25], dtype=np.float32)[:, None, None]

    pixels = processor.preprocess_image(Image.new("RGB", (16, 8), (255, 0, 255)))

    assert pixels.shape == (3, 4, 4)
    assert pixels.dtype == np.float32
    np.testing.assert_allclose(pixels[0], 2.0)
    np.testing.assert_allclose(pixels[1], -2.0)
    np.testing.assert_allclose(pixels[2], 2.0)


def test_text_embedding_is_normalized_and_cached(tmp_path, monkeypatch):
    class Tokenizer:
        def encode(self, text):
            return type("Encoding", (), {"ids": [49406, 1, 49407]})()

    class Session:
        runs = 0

        def run(self, _outputs, inputs):
            Session.runs += 1
            assert inputs["input_ids"].shape == (1, 3)
            return [np.asarray([[3.0, 4.0]], dtype=np.float32)]

    monkeypatch.setattr(onnx_encoder, "_create_session", lambda path: Session())
    model = OnnxModel(tmp_path, {}, cache_size=1)
    processor = type("Processor", (), {"tokenizer": Tokenizer()})()

    first = onnx_encoder.get_text_embedding(model, processor, "cat")
    second = onnx_encoder.get_text_embedding(model, processor, "cat")
    onnx_encoder.get_text_embedding(model, processor, "dog")
    onnx_encoder.get_text_embedding(model, processor, "cat")

    np.testing.assert_allclose(first, [[0.6, 0.8]], rtol=1e-6)
    assert second is first
    assert Session.runs == 3


@pytest.mark.parametrize(
    ("name", "filename"),
    [("text", "text_model.onnx"), ("vision", "vision_model.onnx")],
)
def test_session_is_loaded_once_for_concurrent_warmup_and_search(
    tmp_path, monkeypatch, capsys, name, filename
):
    entered = Event()
    release = Event()
    calls = []
    session = Mock(spec=ort.InferenceSession)

    def create_session(path):
        calls.append(path)
        entered.set()
        assert release.wait(timeout=5)
        return session

    monkeypatch.setattr(onnx_encoder, "_create_session", create_session)
    model = OnnxModel(tmp_path, {}, cache_size=0)
    warmup_method = model.warmup_text if name == "text" else model.warmup_image

    with ThreadPoolExecutor(max_workers=2) as pool:
        warmup = pool.submit(warmup_method)
        try:
            assert entered.wait(timeout=5)
            search_session = pool.submit(lambda: getattr(model, f"{name}_session"))
            assert not search_session.done()
        finally:
            release.set()
        assert warmup.result(timeout=5) is None
        assert search_session.result(timeout=5) is session
    assert calls == [tmp_path / filename]
    assert f"{name} session ready (loaded in " in capsys.readouterr().out


@pytest.mark.parametrize("name", ["text", "vision"])
def test_failed_session_load_can_be_retried(tmp_path, monkeypatch, name):
    session = Mock(spec=ort.InferenceSession)
    create_session = Mock(side_effect=[RuntimeError("load failed"), session])
    monkeypatch.setattr(onnx_encoder, "_create_session", create_session)
    model = OnnxModel(tmp_path, {}, cache_size=0)
    warmup_method = model.warmup_text if name == "text" else model.warmup_image

    with pytest.raises(RuntimeError, match="load failed"):
        warmup_method()
    warmup_method()
    assert getattr(model, f"{name}_session") is session
    assert create_session.call_count == 2
