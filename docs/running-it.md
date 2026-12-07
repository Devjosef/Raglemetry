# Running it for others

**Hosting it, the limits you should know about, and where it goes next.**

Hosting plans checked on 2026-11-19. Hosting plans change, so confirm limits on each provider's pricing page before relying on them. Image size and memory figures measured 2026-12-06.

## Run it

| Command | Does |
|---|---|
| `raglemetry` | run locally and open a browser |
| `raglemetry up --port 9000` | use another port |
| `raglemetry up --no-ollama` | skip Ollama |
| `raglemetry up --no-browser` | do not open a tab |

Docker:

```bash
docker build -t raglemetry .
docker run --rm -p 8000:8000 raglemetry
```

- The image listens on `$PORT` (default 8000), and its health check is `/api/health`.
- **The image builds and runs.** The health check returns 200, and retrieval-only answers and the docs page work inside the container, including with no network. The image uses CPU-only PyTorch and has the embedding model baked in. It is 2.65 GB on disk (616 MB compressed) and uses about 941 MiB of RAM when idle, measured on Docker Desktop on 2026-12-06.
- To reach Ollama on the host from the container, set `OLLAMA_BASE_URL=http://host.docker.internal:11434` and `LLM_MODE=ollama`.

Tested on macOS with Apple silicon. Linux should work, and Windows is untested. `raglemetry test` runs the tests.

## Free hosting

| Option | Fit | Why |
|---|---|---|
| Fully static site | Best fit | No server and no card. Embeddings are computed at build time, retrieval runs in the browser, and visitors bring an OpenRouter key. Needs retrieval rewritten in JavaScript. |
| Google Cloud Run | Possible | Free tier of 240,000 vCPU-seconds and 450,000 GiB-seconds a month, scales to zero. Needs a billing account and a memory setting of at least 1 GiB, since the app uses about 941 MiB. The first request after idle is slow. |
| Render free web service | Does not fit | 512 MB of RAM, and it spins down after 15 minutes idle. The app uses about 941 MiB idle. |
| Hugging Face Spaces | Does not fit | Docker Spaces need a paid plan. Only static Spaces are free. |

The static route can pair a static host with a small rate-limited proxy, such as a Cloudflare Worker.

**Making the image smaller.** The CPU-only PyTorch build is already in the Dockerfile, which removed the CUDA libraries and cut the image from about 10 GB to 2.65 GB. Memory did not fall with it, because the model weights and PyTorch runtime still load into RAM. Running the embedding model directly through ONNX Runtime, without PyTorch, could lower memory further and would need pooling and normalization reimplemented. That is untested, and the retrieval benchmark would need to be re-run to confirm the vectors still match.

## Before it is public

- **Rate limit `/api/chat`.** It has none today.
- **Keep the corpus synthetic.** Do not expose real incident data.
- **Set `RAGLEMETRY_CORS_ORIGINS`** only if the page is hosted on a different origin from the API.
- **Serve over HTTPS.** Visitor OpenRouter keys travel in a request header.
- **Do not set a server `OPENROUTER_API_KEY`** unless you also cap spend.

## Known limits

- No conversation memory. Every question stands alone.
- BM25 only reorders. Candidates come from embeddings.
- Citation checks verify IDs, not support. Asked to verify the current date ("Timestamps say 2024 its end of 2026 verify!"), an earlier version of the app contradicted the user and cited nothing. The prompt now includes the current UTC date, but the example stands: small local models can answer off-evidence questions, and the `no citations` badge flags the missing citations rather than checking whether the claim is true.
- The benchmark is 10 synthetic queries and measures retrieval only.
- No streaming. The page waits for the whole answer.
- No rate limiting or authentication on `/api/chat`.
- Memory use is about 941 MiB idle, too much for 512 MB free tiers.
- The vector store uses pickle. Only point `data/vectorstore/` at a folder you trust.

## Non-goals and post-launch work

**Conversation memory is a deliberate non-goal.** Retrieval follows the question just asked, and mixing in earlier turns changes what gets retrieved in ways that are hard to reason about or test. Each question stands alone by design.

**Direct ONNX Runtime embeddings** are an optimization, which is being considered. CPU-only PyTorch is already done. ONNX matters only when hosting on a small free tier, this might be scheduled.

**A reranker** I can improve Hit@1 by reordering the top results with a stronger model. It is a nice later improvement that i have as a future goal.

## What comes next

| Step | Why it matters |
|---|---|
| Stream answers | The first word arrives in seconds instead of the whole answer in tens of seconds. |
| Rate limit and cap spend | Required before any public free tier. |
| Free hosting | A fully static site, or Cloud Run with a slimmed image. |
| Measure real citation quality | Run the model on the benchmark queries and score whether cited evidence supports each claim. |
| Union of cosine and BM25 candidates | Lets exact-token matches in even when embeddings miss them. |
| Time-aware retrieval | Prefers evidence near the incident window, since incident questions are usually about "when". |
| Live connectors | Pull from log, metrics, and git services, behind an allowlist and the same redaction. |
| CI | Runs tests and a Docker build on every push, once the repository has a remote. |

## Extending it

**A model provider.** Implement `LLMProvider` in `raglemetry/generation/` (`generate` and `health_check`), register it in `raglemetry/generation/__init__.py`, and add its settings to `raglemetry/config.py`.

**An evidence type.**

1. Add the type to the `source_type` literal in `raglemetry/types.py`.
2. Add a color rule for `data-type="<type>"` in `web/style.css`.
3. Add a label in `SOURCE_LABELS` in `web/app.js`.
4. Add a reader to `raglemetry/ingest.py` and a flag in `raglemetry/cli.py`.

**A documentation page.** Save a Markdown file in `docs/`, then add its slug and file name to `DOC_PAGES` in `raglemetry/api.py`. The order of that list is the order of the sidebar, and the first heading is the page title.

If you find a problem, keep the question you asked, the answer you got, and the sources the page showed. That is usually enough to reproduce it.