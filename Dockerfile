FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Fetch ONNX MiniLM artifacts at build time (before HF_HUB_OFFLINE=1)
RUN mkdir -p /app/models/onnx-minilm && \
    BASE="https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main" && \
    curl -fsSL "$BASE/onnx/model.onnx" -o /app/models/onnx-minilm/model.onnx && \
    for f in config.json tokenizer.json tokenizer_config.json special_tokens_map.json vocab.txt; do \
      curl -fsSL "$BASE/$f" -o "/app/models/onnx-minilm/$f"; \
    done && \
    ls -lh /app/models/onnx-minilm/

ENV HF_HUB_OFFLINE=1 \
    ONNX_MODEL_PATH=/app/models/onnx-minilm/model.onnx

EXPOSE 8000

HEALTHCHECK --start-period=90s CMD curl --fail http://localhost:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn raglemetry.api:app --host 0.0.0.0 --port ${PORT:-8000}"]