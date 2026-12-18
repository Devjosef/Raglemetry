FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV HF_HUB_OFFLINE=1 \
    ONNX_MODEL_PATH=/app/models/onnx-minilm/model.onnx

EXPOSE 8001

HEALTHCHECK --start-period=90s CMD curl --fail http://localhost:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn raglemetry.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
