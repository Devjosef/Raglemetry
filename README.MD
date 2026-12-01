# Raglemetry

Local-first RAG prototype for incident diagnosis. Retrieval works out of the box; optional Ollama or OpenRouter key enables generation.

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

## Status

- `raglemetry test` runs 31 tests, all passing at the time of writing.
- The retrieval benchmark (10 synthetic queries) gives Hit@5 100%, Hit@1 60%, and MRR 0.783. It measures retrieval only, on a small synthetic set.
- Citation checks confirm a cited source was retrieved. They do not confirm the source supports the claim.
- Each question stands alone. There is no conversation memory, by design.
- The Docker image builds and runs. The health check at `/api/health` returns 200, and retrieval-only answers work inside the container. The image is large, about 10 GB, because it includes CUDA PyTorch.

## Documentation

The notes are in [docs/](docs/) and are served by the running app at `/docs.html`.

## License

MIT. See [LICENSE](LICENSE).
