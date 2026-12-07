# Raglemetry

Local RAG prototype for incident diagnosis. Retrieval works out of the box; an optional Ollama or OpenRouter key enables generation.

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

Opens http://localhost:8000. With Ollama installed, the first run pulls Mistral and answers are written by the model. Without it, the app runs in retrieval-only mode and shows the matching evidence. Paste an OpenRouter key in the page to get written answers without Ollama.

| Command | Does |
|---|---|
| `raglemetry` | start everything |
| `raglemetry ingest` | build a corpus from your own data |
| `raglemetry test` | run the tests |
| `raglemetry eval` | run the retrieval benchmark |

## Run with Docker

```bash
docker build -t raglemetry .
docker run --rm -p 8000:8000 raglemetry
```

The image uses CPU-only PyTorch and has the embedding model baked in, so it starts without downloading anything. It is 2.65 GB on disk (616 MB compressed). Memory use is about 941 MiB when idle, measured on Docker Desktop, so plan for a host with at least 1 to 2 GB.

## Status

- `raglemetry test` runs 31 tests, all passing at the time of writing.
- The retrieval benchmark (10 synthetic queries) gives Hit@5 100%, Hit@1 60%, and MRR 0.783. It measures retrieval only, on a small synthetic set.
- The Docker image builds and runs. `/api/health` returns 200, and retrieval-only answers work inside the container.

## Known limits

- Citation checks confirm that a cited source was retrieved. They do not confirm the source supports the claim.
- Each question stands alone. There is no conversation memory, by design.
- Small local models can answer questions that are not about the evidence. The prompt includes the current UTC date, supplied by the server and not citable, so date questions get a sensible answer, and such answers are flagged as having no citations.

## Documentation

The notes are in [docs/](docs/) and are served by the running app at `/docs.html`.

## License

MIT. See [LICENSE](LICENSE).
