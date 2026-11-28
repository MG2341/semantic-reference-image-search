# ONNX vs PyTorch comparison

Model `openai/clip-vit-base-patch32@main`, 204 text queries, 20 synthetic images, top-10 ranked against the stored matrix. Cosine and overlap are relative to the PyTorch vector; latency is encoder-only, single request, CPU, ONNX query cache disabled.

## Text queries

| Encoder | Cosine mean | Cosine min | Top-10 overlap (mean) | Identical top-10 | Median ms | Mean ms |
|---|---|---|---|---|---|---|
| PyTorch (reference) | 1.000000 | 1.000000 | 10.00 / 10 | 204 / 204 | 17.7 | 18.3 |
| ONNX float32 | 1.000000 | 1.000000 | 10.00 / 10 | 204 / 204 | 11.3 | 11.8 |
| ONNX int8 | 0.898872 | 0.597163 | 3.60 / 10 | 0 / 204 | 4.2 | 4.5 |

## Image tower

| Encoder | Cosine mean | Cosine min | Top-10 overlap (mean) | Identical top-10 | Median ms | Mean ms |
|---|---|---|---|---|---|---|
| ONNX float32 image tower | 1.000000 | 1.000000 | 10.00 / 10 | 20 / 20 | 42.3 | 77.6 |
| PyTorch image tower (latency only) | | | | | 59.0 | 62.6 |

## int8

int8 misses the thresholds (mean cosine 0.8989 < 0.99 or mean overlap 3.60 < 9/10): keep float32.

## Result

PASSED: float32 cosine >= 0.999 and identical top-10 for every query and image.
