FROM python:3.12-slim

ARG CLIP_MODEL_NAME=openai/clip-vit-base-patch32
ARG CLIP_MODEL_REVISION=main

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SEARCH_SNAPSHOT_DIR=/app/search_snapshot \
    HF_HOME=/opt/huggingface \
    CLIP_MODEL_NAME=${CLIP_MODEL_NAME} \
    CLIP_MODEL_REVISION=${CLIP_MODEL_REVISION}

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN python -c "import os; from transformers import CLIPModel, CLIPProcessor; name = os.environ['CLIP_MODEL_NAME']; revision = os.environ['CLIP_MODEL_REVISION']; CLIPModel.from_pretrained(name, revision=revision); CLIPProcessor.from_pretrained(name, revision=revision)"
RUN HF_HUB_OFFLINE=1 python -c "import os; from transformers import CLIPModel, CLIPProcessor; name = os.environ['CLIP_MODEL_NAME']; revision = os.environ['CLIP_MODEL_REVISION']; CLIPModel.from_pretrained(name, revision=revision); CLIPProcessor.from_pretrained(name, revision=revision)"
ENV HF_HUB_OFFLINE=1

COPY app ./app
COPY web.py index.html ./
COPY search_snapshot ./search_snapshot

EXPOSE 8080

CMD ["sh", "-c", "uvicorn web:app --host 0.0.0.0 --port ${PORT:-8080}"]
