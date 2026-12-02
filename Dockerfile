FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

ENV HF_HUB_OFFLINE=1

COPY . .

EXPOSE 8000

HEALTHCHECK --start-period=90s CMD curl --fail http://localhost:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn raglemetry.api:app --host 0.0.0.0 --port ${PORT:-8000}"]