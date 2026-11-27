FROM python:3.12-slim AS onnx-export

ARG CLIP_MODEL_NAME=openai/clip-vit-base-patch32
ARG CLIP_MODEL_REVISION=main

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/huggingface

WORKDIR /build

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY export_onnx_model.py ./
# The export fails the build if ONNX embeddings drift from the PyTorch model.
RUN python export_onnx_model.py \
    --output /onnx_model \
    --model-name "${CLIP_MODEL_NAME}" \
    --model-revision "${CLIP_MODEL_REVISION}"


FROM python:3.12-slim

ARG CLIP_MODEL_NAME=openai/clip-vit-base-patch32
ARG CLIP_MODEL_REVISION=main

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SEARCH_SNAPSHOT_DIR=/app/search_snapshot \
    ONNX_MODEL_DIR=/app/onnx_model \
    CLIP_MODEL_NAME=${CLIP_MODEL_NAME} \
    CLIP_MODEL_REVISION=${CLIP_MODEL_REVISION}

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY --from=onnx-export /onnx_model ./onnx_model
COPY app ./app
COPY web.py index.html ./
COPY search_snapshot ./search_snapshot

EXPOSE 8080

CMD ["sh", "-c", "uvicorn web:app --host 0.0.0.0 --port ${PORT:-8080}"]
