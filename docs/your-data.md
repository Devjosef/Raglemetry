# Your data

**Point Raglemetry at your own git history, logs, runbooks, and metrics.**

`raglemetry ingest` reads local sources, redacts credential-like values, and writes a corpus file. `raglemetry up --corpus` then answers questions from it.

```bash
raglemetry ingest --git ~/code/service --logs /var/log/service --runbooks ~/runbooks --metrics ~/exports
raglemetry up --corpus data/ingested/corpus.yaml
```

Each source flag can be repeated, and at least one is required. The default output is `data/ingested/corpus.yaml`, which is excluded from git and from the Docker image. A different `--out` is fine, but never the bundled `data/corpus.yaml`: the command refuses.

## Sources

| Flag | Reads | Becomes | Label in the page |
|---|---|---|---|
| `--git REPO` | Commit history, up to `--max-commits` (200) | One document per commit with author, date, message, and changed files | commit |
| `--logs PATH` | `.log`, `.txt`, `.out` files | Chunks of 20 lines, with severity | log |
| `--runbooks PATH` | `.md`, `.markdown` files | One document per section, split at headings and at 1,500 characters | runbook |
| `--metrics PATH` | `.json`, `.jsonl`, `.csv` files | Chunks of 15 rows | metric |

A flag takes a single file or a folder. Folders are searched recursively, skipping `.git`, `.venv`, `venv`, `node_modules`, and `__pycache__`. Metrics use the internal type `database_telemetry`, named after the bundled dataset, but they cover any numeric export.

**Metrics formats:** CSV with a header row, JSON as a list of objects (or an object whose first list-of-objects value holds the rows, such as `{"samples": [...]}`), or JSONL with one object per line. A column named `timestamp`, `time`, `ts`, `date`, `datetime`, or `@timestamp` sets the document time. ISO strings and Unix seconds or milliseconds work. Otherwise the file's modification time is used. A file that cannot be parsed is skipped with a warning, and the rest carry on.

## Redaction

Before anything is written, these are replaced with `[REDACTED]`:

- Values after `password`, `passwd`, `pwd`, `secret`, `token`, `api_key`, or `access_key` with `=` or `:`
- `Bearer` tokens
- Keys starting `sk-`, `ghp_`, `gho_`, `ghu_`, `ghs_`, or `ghr_`, and AWS access key IDs (`AKIA...`)
- PEM private key blocks

The command tells you how many values it redacted. Pattern matching cannot catch every secret, so read the output file before you share it.

## Limits

| Limit | Value |
|---|---|
| Commits | 200 per repository (`--max-commits`) |
| Documents | 5,000 in total, newest kept (`--max-docs`) |
| Files per folder | 500 |
| Log lines per file | last 10,000, each cut at 300 characters |
| Metric rows per file | last 5,000 |
| File size read | last 20 MB |
| Document size | 1,500 characters |

The size cap keeps five retrieved documents inside a local model's context window and the embedding model's reading window.

## Where your data goes

**Is my data sent anywhere?** With Ollama, no. It stays on your machine. With OpenRouter, the question and the retrieved evidence go to OpenRouter and the model provider as prompt text.

**Where is it stored?** The bundled corpus is `data/corpus.yaml`. Ingested corpora go to `data/ingested/`. The embedding cache is `data/vectorstore/`. Both of the last two are ignored by git.

**Can I keep everything offline?** Yes, after the first run. The embedding model is cached in `~/.cache/huggingface` and the Ollama model is on disk. Set `HF_HUB_OFFLINE=1` to stop the embedding library from checking the network.

Keep any public demo on the bundled synthetic corpus, and do not put real incident data on a site other people can reach.

## When something looks wrong

| Symptom | Likely cause |
|---|---|
| `is not a git repository` | The path has no `.git` folder. Point at the repository root. |
| `Nothing to ingest` | No files matched the extensions, or the files were empty. |
| `skipped ...: ...` warning | A metrics file is not valid JSON, JSONL, or CSV. |
| Answers ignore a log line you expect | Logs are chunked by 20 lines. Check the line is within the last 10,000 and that `--max-docs` did not drop it. |
| Startup is slow | The whole corpus is embedded at start. Lower `--max-docs` or narrow the sources. |
