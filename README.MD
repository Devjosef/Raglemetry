# Raglemetry

Incident question answering over a committed synthetic corpus. A chat interface retrieves evidence, generates a grounded answer when a provider is configured, and checks citation IDs.

**Live demo:** Not deployed.
**Repository:** [Devjosef/raglemetry](https://github.com/Devjosef/raglemetry)

## System

1. Encode the query with Sentence Transformers.
2. Combine cosine similarity and BM25 scores.
3. Build a prompt with numbered evidence.
4. Generate with OpenRouter or optional Ollama.
5. Validate citation IDs against retrieved evidence.

The local vector store persists embeddings under `data/vectorstore/`. The source corpus and evaluation set are in `data/`.

## Run locally

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
raglemetry
```

`raglemetry` starts Ollama, pulls Mistral on first run, launches the API and chat page, and opens http://localhost:8000. Without Ollama it starts in retrieval-only mode, and visitors can paste an OpenRouter key in the page.

| Command | Does |
|---|---|
| `raglemetry up [--port N] [--model M] [--corpus FILE] [--no-ollama] [--no-browser]` | start everything (default) |
| `raglemetry ingest --git REPO --logs PATH --runbooks PATH --metrics PATH` | build a corpus from your own data |
| `raglemetry test` | run the tests |
| `raglemetry eval` | run the retrieval benchmark |

### Your own data

```bash
raglemetry ingest --git ~/code/service --logs /var/log/service --runbooks ~/runbooks --metrics ~/exports
raglemetry up --corpus data/ingested/corpus.yaml
```

Sources are read from disk: git history (commits and changed files), `.log`/`.txt`/`.out` logs, Markdown runbooks, and JSON, JSONL, or CSV metrics. Each flag can be repeated. Credential-like values (passwords, tokens, bearer headers, API keys, private keys) are redacted before anything is written, but review the output before sharing it. Retrieved evidence is sent to the model as prompt text, so use Ollama to keep it on your machine. Ingested corpora stay out of git and the Docker image.

### Chat UI

A static chat front end in `web/` talks to a FastAPI backend in `raglemetry/api.py`. The server serves the chat page and `POST /api/chat`. Visitors can paste their own OpenRouter key in the page; it stays in the browser tab and is sent per request as `X-OpenRouter-Key`.

To host the `web/` files separately, set `window.RAGLEMETRY_API` to the API URL in `web/index.html` and list the site origin in `RAGLEMETRY_CORS_ORIGINS`.

### OpenRouter

```bash
export OPENROUTER_API_KEY=your_key
uvicorn raglemetry.api:app --port 8000
```

Set the key as an environment variable or platform secret. Do not commit credentials.

### Ollama

```bash
ollama serve
ollama pull mistral
export LLM_MODE=ollama OLLAMA_MODEL=mistral
uvicorn raglemetry.api:app --port 8000
```

Ollama is optional.

## Evaluation

Run `python -m raglemetry.evaluation.benchmark`.

On the committed 10-query set:

| Metric | Result |
|---|---:|
| Hit@1 | 70% |
| Hit@5 | 100% |
| MRR | 0.833 |

The benchmark uses synthetic citations mapped to retrieved documents. Its citation precision does not measure LLM citation quality.

## Deployment

Build and run the root `Dockerfile`, or deploy it to Hugging Face Spaces, Render, Railway, or Fly.io. Configure `OPENROUTER_API_KEY` through the platform's secret manager. No key is required for retrieval-only mode.

## Limits

- The corpus is synthetic and static.
- No file uploads or live service integrations.
- Citation validation checks evidence IDs, not factual support.
- Generated answers depend on the configured model.
- No demo is currently deployed.

## Files

- `raglemetry/api.py`: chat API
- `raglemetry/cli.py`: the `raglemetry` command
- `raglemetry/ingest.py`: corpus ingestion from git, logs, runbooks, and metrics
- `web/`: static chat front end
- `raglemetry/`: ingestion, retrieval, prompt, provider, citation, and evaluation modules
- `data/corpus.yaml`: synthetic evidence
- `data/evaluation.yaml`: labeled retrieval queries
- `tests/test_rag_core.py`: core tests
- `tests/test_api.py`: chat API tests
- `tests/test_ingest.py`: ingestion and CLI tests
- `Dockerfile`: container deployment

## License

MIT. See [LICENSE](LICENSE).
