# Raglemetry

Incident diagnosis RAG service with hybrid retrieval out of the box and optional browser-side OpenRouter BYOK.

Ask a question about logs, commits, metrics, and runbooks. Each answer uses inline `[evidence_N]` citations. Responses are checked against retrieved evidence for missing sentence citations, unknown IDs, and causality/root-cause warnings. It ships with a small synthetic incident corpus, so you can try it without any data of your own.

## Run locally

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
raglemetry
```
This opens http://localhost:8000.

By default the app runs in retrieval-only mode (`LLM_MODE=none`). It returns ranked evidence and citations without server-side LLM calls.

Paste an OpenRouter key in the UI to stream generation requests directly from your browser to OpenRouter. The key is stored in browser `sessionStorage` and is never sent to the Raglemetry server.

For local server-side generation via `/api/chat`, set `LLM_MODE=ollama` (with `OLLAMA_MODEL` and `OLLAMA_BASE_URL` as needed). This streams NDJSON responses (`stream: true`) with server-side verification metadata.

| Command | Does |
|---|---|
| `raglemetry` | Start everything |
| `raglemetry ingest` | Build a corpus from your own data |
| `pytest` | Run the tests |
| `raglemetry eval` | Run the retrieval benchmark |

## Verification & API

- `POST /api/chat` returns verification metadata (`ok`, `missing_citation_sentences`, `unknown_ids`, `warnings`) on non-streaming responses. When streaming, it returns the same metadata in the final NDJSON `done` event.
- `POST /api/verify-response` normalizes grouped, numeric, and post-period citations. It accepts shorthand `source_type` aliases (`log`, `git`, `telemetry`) alongside canonical types. It emits warnings for revert commits, runbooks, and missing root-cause hints.
- The UI surfaces HALT, unverified citations, uncited sentence counts, and verification warning flags directly on assistant messages.

## CI/CD incident triage

The repository includes [.github/workflows/triage.yml](.github/workflows/triage.yml) for automated incident triage on `workflow_dispatch` and `push` to `main` (no `pull_request_target` or fork PR secret exposure).

- **Scrubbing & ingest gate:** Collects the last 20 commits without author names/emails, redacts bearer/basic headers, JWTs, AWS `AKIA` keys, `key=value` secrets, emails, query strings, and `.internal`/`.corp`/`.local`/`.lan` hostnames, and refuses to ingest an empty corpus.
- **Key & fallback handling:** Uses `secrets.OPENROUTER_API_KEY` in `openrouter` mode when configured, or falls back to `LLM_MODE=none`. On `401`, `403`, `429`, `5xx`, network/timeout errors, or invalid JSON, it restarts the container with `LLM_MODE=none`, re-ingests from the persisted `raglemetry-corpus` volume (`/app/incident-corpus`), and retries `/api/chat`.
- **Non-blocking reporting:** Emits `::warning::` annotations for `HALT`, `unknown_ids`, uncited sentences, verification warnings, and `verification.ok=false`, writes the summary to `$GITHUB_STEP_SUMMARY`, uploads `raglemetry-triage-report` (`/tmp/triage_report.md`), and cleans up the container and volume.

## Run with Docker

```bash
docker build -t raglemetry .
docker run --rm -e LLM_MODE=none -p 8000:8000 raglemetry
```

Embeddings run via ONNX Runtime (`onnxruntime`) with the embedding model baked in. The container starts without downloading anything or pulling full PyTorch. Re-measure image size and idle/capped RAM usage after updating the Dockerfile if you still quote exact numbers.

The earlier container footprint (~952.5 MiB measured under a 1 GB cap) exceeded free-tier memory limits such as Northflank's 512 MB plan. Raglemetry is therefore not hosted as a live free-tier demo. See the portfolio showcase video for a walkthrough, or pull and run the Docker image locally (`LLM_MODE=none`, no server-side `OPENROUTER_API_KEY`, port 8000).

## Status

- `pytest` passes across the test suite (49 tests). It covers `/api/chat` NDJSON streaming, prompt verification checks, API tests, and retrieval-only / OpenRouter BYOK flows.
- The retrieval benchmark (10 synthetic queries) gives Hit@5 100%, Hit@1 60%, and MRR 0.783. It measures retrieval only, on a small synthetic set.
- The Docker image builds and runs. `/api/health` returns 200, and retrieval-only answers work inside the container.

## Known limits

- Verification checks sentence-level `[evidence_N]` coverage, ID validity, and heuristic warnings (reverts, runbooks, root-cause hints). It does not prove semantic entailment or HALT correctness on multi-line outputs.
- Each question stands alone. There is no conversation memory, by design.
- Browser BYOK keys stay in `sessionStorage` for the current tab; CI/CD triage uses a repository/environment secret (`OPENROUTER_API_KEY`) and relies on branch protection and environment approvals for access control. If no key is set, the app stays in retrieval-only mode.

## Documentation

The notes are in [docs/](docs/) and are served by the running app at `/docs.html`.

## License

MIT. See [LICENSE](LICENSE).