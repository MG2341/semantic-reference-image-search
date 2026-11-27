import json

import numpy as np
import pytest
from PIL import Image

from app.services.onnx_encoder import OnnxClipEncoder


def test_encoder_rejects_model_that_does_not_match_configuration(tmp_path):
    (tmp_path / "manifest.json").write_text(
        json.dumps({"model_name": "other/model", "model_revision": "main"}),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="does not match"):
        OnnxClipEncoder(tmp_path, "openai/clip-vit-base-patch32", "main")


def test_preprocess_image_resizes_crops_and_normalizes():
    encoder = object.__new__(OnnxClipEncoder)
    encoder._resize_shortest_edge = 4
    encoder._crop_size = 4
    encoder._mean = np.asarray([0.5, 0.5, 0.5], dtype=np.float32)[:, None, None]
    encoder._std = np.asarray([0.25, 0.25, 0.25], dtype=np.float32)[:, None, None]

    pixels = encoder.preprocess_image(Image.new("RGB", (16, 8), (255, 0, 255)))

    assert pixels.shape == (3, 4, 4)
    assert pixels.dtype == np.float32
    np.testing.assert_allclose(pixels[0], 2.0)
    np.testing.assert_allclose(pixels[1], -2.0)
    np.testing.assert_allclose(pixels[2], 2.0)
