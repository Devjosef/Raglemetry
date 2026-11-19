FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

HEALTHCHECK --start-period=90s CMD curl --fail http://localhost:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn raglemetry.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
