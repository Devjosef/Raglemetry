# How it works

**One question in, one checked answer out.**

Everything runs in a single Python process: the retriever, the pipeline, and the API that also serves the chat page.

## Data flow

```text
Question -> embed -> top-k by cosine -> rescore with BM25 -> numbered evidence prompt
         -> model -> citation check -> answer + typed sources
```

1. The browser posts `{"question": "..."}` to `/api/chat`. Questions are 1 to 1,000 characters.
2. The retriever embeds the question and takes the top 5 documents by cosine similarity.
3. Those 5 are rescored with BM25 and fused into the final order.
4. The prompt builder numbers them `evidence_1` to `evidence_5` and maps each number to a document ID.
5. The provider generates an answer.
6. The citation checker finds every `evidence_N` token and marks it valid or unverified.
7. The API returns the answer, model, latency, citation results, and the evidence list.

If generation fails, the answer is an error message and the retrieved evidence is still returned.

## Components

| Layer | Module | Responsibility |
|---|---|---|
| Corpus | `raglemetry/corpus/loader.py` | Loads evidence documents from YAML |
| Embeddings | `raglemetry/retrieval/embeddings.py` | all-MiniLM-L6-v2 on CPU, loaded once per process |
| Vector store | `raglemetry/retrieval/vectorstore.py` | In-memory cosine similarity, pickled under `data/vectorstore/` |
| Retriever | `raglemetry/retrieval/hybrid.py` | Cosine candidates rescored with BM25 |
| Prompt | `raglemetry/prompt/__init__.py` | Builds the grounded prompt and the evidence map |
| Providers | `raglemetry/generation/` | Ollama and OpenRouter clients behind one interface |
| Citations | `raglemetry/citation/__init__.py` | Extracts and validates evidence IDs |
| Pipeline | `raglemetry/pipeline.py` | Retrieve, prompt, generate, validate |
| API | `raglemetry/api.py` | Chat, health, docs, and static files |
| Chat page | `web/` | HTML, CSS, and JavaScript, no build step |
| Ingestion | `raglemetry/ingest.py` | Builds a corpus from git, logs, runbooks, and metrics |
| Command | `raglemetry/cli.py` | `up`, `ingest`, `test`, `eval` |

## Retrieval

```text
fused = 0.7 * cosine + 0.3 * (bm25 / max_bm25)
```

- Candidates come from embeddings only. BM25 reorders the top-k cosine results and cannot add a document the embeddings missed.
- BM25 tokenizes by lowercase whitespace, so hashes, error strings, and IDs match exactly.
- Startup re-embeds the whole corpus and overwrites `data/vectorstore/`. This is instant for 15 documents and noticeable for thousands.
- Defaults: `RETRIEVAL_K=5`, `HYBRID_ALPHA=0.7`.

## Prompt

An instruction, the evidence, then the question. The instruction asks the model to answer only from the evidence, to cite each claim as `[evidence_N]` with one ID per pair of brackets, and to say when the evidence is not enough. Each evidence block carries its ID, type, timestamp, metadata, and content. There is no conversation history. `evidence_1` means the first document retrieved for that question.

## Generation

| Provider | Endpoint | Notes |
|---|---|---|
| Ollama | `POST /api/generate` | Non-streaming, temperature 0.2 via `options`, 120 s timeout |
| OpenRouter | `POST /chat/completions` | Non-streaming, 1,024 max tokens, timeout from `LLM_TIMEOUT` (30 s by default) |

- `LLM_MODE=auto` uses OpenRouter when `OPENROUTER_API_KEY` is set and no provider otherwise. `raglemetry up` sets `LLM_MODE=ollama` when it connects to Ollama.
- An `X-OpenRouter-Key` header on `/api/chat` overrides the server provider for that request only.

## Citation check

- Every `evidence_N` token counts, with or without brackets, in any case, including `[evidence_1, evidence_5]`.
- A citation is valid when that `evidence_N` is in the retrieved set. Precision is valid divided by total, and `1.0` when there are none.
- The check proves a cited document exists. It does not prove the document supports the claim.

## Chat page

- Static files in `web/`, served with `Cache-Control: no-cache` so updates reach visitors at once.
- The answer is split on `evidence_N` tokens. Text becomes text nodes and citations become buttons colored by evidence type. Nothing from the model is inserted as HTML.
- A visitor's OpenRouter key lives in `sessionStorage` and is sent per request.

## API

| Endpoint | Method | Description |
|---|---|---|
| `/` | `GET` | Chat page |
| `/docs.html` | `GET` | This documentation |
| `/api/chat` | `POST` | Answer a question, with citations and evidence |
| `/api/health` | `GET` | Connected provider and model, or `none` |
| `/api/docs` | `GET` | Documentation pages in order (slug, title, file) |
| `/docs-src/<file>` | `GET` | Raw Markdown for a documentation page |
| `/api/reference` | `GET` | Interactive OpenAPI reference |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `LLM_MODE` | `auto` | `auto`, `openrouter`, `ollama`, or `none` |
| `OPENROUTER_API_KEY` | empty | Server-side OpenRouter key |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | OpenRouter model |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server |
| `OLLAMA_MODEL` | `mistral` | Ollama model |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Embedding model |
| `EMBEDDING_DEVICE` | `cpu` | Embedding device |
| `RETRIEVAL_K` | `5` | Documents per question |
| `HYBRID_ALPHA` | `0.7` | Weight of cosine versus BM25 |
| `LLM_TIMEOUT` | `30000` | OpenRouter timeout in milliseconds |
| `RAGLEMETRY_CORPUS_FILE` | bundled corpus | Corpus file to load |
| `RAGLEMETRY_CORS_ORIGINS` | empty | Comma-separated origins allowed to call the API |
| `PORT` | `8000` | Port in the Docker image |

## Evaluation

`raglemetry eval` runs the retrieval benchmark on the bundled 10 queries and 15 documents.

| Metric | Result |
|---|---:|
| Hit@1 | 60% |
| Hit@5 | 100% |
| MRR | 0.783 |

**Is Hit@1 of 60% a weak result?** Hit@5 is 100%, so the right document is nearly always among the five the model sees. The set is small and synthetic, so treat these numbers as a regression check, not a measure of real-world quality.

**Does the benchmark measure the model's citations?** No. It maps synthetic citations onto retrieved documents, so it measures retrieval only.
