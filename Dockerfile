FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENCODER=onnx \
    ONNX_MODEL_DIR=/app/onnx_model \
    SEARCH_SNAPSHOT_DIR=/app/search_snapshot

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Server dependencies only: no torch or transformers.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Git-ignored files, created locally by scripts/export_onnx.py and
# prepare_search_snapshot.py before `docker build`.
COPY onnx_model/text_model.onnx onnx_model/vision_model.onnx onnx_model/tokenizer.json onnx_model/preprocessor_config.json onnx_model/manifest.json ./onnx_model/
COPY search_snapshot ./search_snapshot

COPY app ./app
COPY web.py index.html ./

EXPOSE 8080

CMD ["sh", "-c", "uvicorn web:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
