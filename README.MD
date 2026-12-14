# Raglemetry

Incident diagnosis RAG service with hybrid retrieval out of the box and optional browser-side OpenRouter BYOK.

![Raglemetry answering an incident question with cited evidence](docs/prompt-answer-reasons.png)

Ask a question about logs, commits, metrics, and runbooks. Each answer cites its evidence, and every citation is checked against what was retrieved. It ships with a small synthetic incident corpus, so you can try it without any data of your own.

## Run locally

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
raglemetry
```

Opens <http://localhost:8000>. By default in retrieval-only mode (`LLM_MODE=none`), the app returns ranked evidence and citations without server-side LLM calls. Paste an OpenRouter key in the UI (stored in browser `sessionStorage`) to stream generation requests directly from your browser to OpenRouter without sending your key to the Raglemetry server. For local server-side generation via `/api/chat`, set `LLM_MODE=ollama` (with `OLLAMA_MODEL` and `OLLAMA_BASE_URL` as needed), which streams NDJSON responses (`stream: true`) progressively to the UI.

| Command | Does |
| --- | --- |
| `raglemetry` | start everything |
| `raglemetry ingest` | build a corpus from your own data |
| `pytest` | run the tests |
| `raglemetry eval` | run the retrieval benchmark |

## Run with Docker

```bash
docker build -t raglemetry .
docker run --rm -e LLM_MODE=none -p 8000:8000 raglemetry
```

The image uses CPU-only PyTorch and has the embedding model baked in, so it starts without downloading anything. It is 2.65 GB on disk (616 MB compressed). Memory use is about 941 MiB when idle, measured on Docker Desktop, so plan for a host or container with at least 1 to 2 GB of RAM.

Because the container footprint (~952.5 MiB measured under a 1 GB cap) exceeds free-tier memory limits such as Northflank's 512 MB plan, Raglemetry is not hosted as a live free-tier demo—see the portfolio showcase video for a walkthrough, or pull and run the Docker image locally (`LLM_MODE=none`, no server-side `OPENROUTER_API_KEY`, port 8000).

## Status

- `pytest` passes across the test suite, including `/api/chat` NDJSON streaming, citation checks, and retrieval-only / OpenRouter BYOK tests.
- The retrieval benchmark (10 synthetic queries) gives Hit@5 100%, Hit@1 60%, and MRR 0.783. It measures retrieval only, on a small synthetic set.
- The Docker image builds and runs. `/api/health` returns 200, and retrieval-only answers work inside the container.

## Known limits

- Citation checks confirm that a cited source was retrieved. They do not confirm the source supports the claim.
- Each question stands alone. There is no conversation memory, by design.
- OpenRouter API keys entered in the UI are kept in `sessionStorage` for the current browser tab and called directly from the client; if no key is set, the app stays in retrieval-only mode.

## Documentation

The notes are in [`docs/`](docs/) and are served by the running app at `/docs.html`.

## License

MIT. See [`LICENSE`](LICENSE).