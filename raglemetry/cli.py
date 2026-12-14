import argparse
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections import Counter
from pathlib import Path
from typing import List, Optional

import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "qwen2.5-coder:7b"
DEFAULT_OLLAMA_URL = "http://localhost:11434"


def ollama_has_model(tags: dict, model: str) -> bool:
    target = model if ":" in model else f"{model}:latest"
    return target in [item.get("name") for item in tags.get("models", [])]


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _ollama_tags(base_url: str) -> Optional[dict]:
    try:
        response = requests.get(f"{base_url}/api/tags", timeout=2)
        return response.json() if response.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def _start_ollama(binary: str, base_url: str) -> Optional[subprocess.Popen]:
    process = subprocess.Popen([binary, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        if _ollama_tags(base_url) is not None:
            return process
        time.sleep(1)
    process.terminate()
    return None


def _open_when_ready(url: str):
    for _ in range(180):
        try:
            if requests.get(f"{url}/api/health", timeout=1).status_code == 200:
                webbrowser.open(url)
                return
        except requests.RequestException:
            pass
        time.sleep(1)


def cmd_up(args) -> int:
    if port_in_use(args.port):
        print(f"Port {args.port} is already in use. Pick another with --port.", file=sys.stderr)
        return 1

    if args.corpus:
        corpus = Path(args.corpus).expanduser().resolve()
        if not corpus.is_file():
            print(f"Corpus file not found: {corpus}", file=sys.stderr)
            return 1
        os.environ["RAGLEMETRY_CORPUS_FILE"] = str(corpus)

    ollama_process = None
    explicit_mode = os.environ.get("LLM_MODE", "auto")
    wants_ollama = not args.no_ollama and explicit_mode in ("auto", "ollama")
    model = args.model or os.environ.get("OLLAMA_MODEL", DEFAULT_MODEL)
    base_url = os.environ.get("OLLAMA_BASE_URL", DEFAULT_OLLAMA_URL).rstrip("/")
    mode = "none"

    if wants_ollama:
        binary = shutil.which("ollama")
        if not binary:
            print("Ollama is not installed. Install it (brew install ollama or https://ollama.com), or set OPENROUTER_API_KEY.")
        else:
            tags = _ollama_tags(base_url)
            if tags is None:
                print("Starting Ollama.")
                ollama_process = _start_ollama(binary, base_url)
                tags = _ollama_tags(base_url) if ollama_process else None
            if tags is None:
                print("Could not start Ollama.", file=sys.stderr)
            else:
                if not ollama_has_model(tags, model):
                    print(f"Pulling {model} (first run only).")
                    if subprocess.call([binary, "pull", model]) != 0:
                        print(f"Could not pull {model}.", file=sys.stderr)
                        tags = None
                if tags is not None:
                    os.environ["LLM_MODE"] = "ollama"
                    os.environ["OLLAMA_MODEL"] = model
                    os.environ["OLLAMA_BASE_URL"] = base_url
                    mode = "ollama"

    if mode == "none" and explicit_mode == "auto" and not os.environ.get("OPENROUTER_API_KEY"):
        print("No model connected. Answers will be retrieval-only unless a visitor adds an OpenRouter key in the page.")

    url = f"http://127.0.0.1:{args.port}"
    source = os.environ.get("RAGLEMETRY_CORPUS_FILE") or "synthetic corpus"
    if mode == "ollama":
        label = model
    elif os.environ.get("OPENROUTER_API_KEY") and explicit_mode in ("auto", "openrouter"):
        label = "openrouter"
    else:
        label = "none"
    print(f"Raglemetry on {url} | model: {label} | corpus: {source}")

    if not args.no_browser:
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()

    try:
        import uvicorn

        uvicorn.run("raglemetry.api:app", host="127.0.0.1", port=args.port, log_level="warning")
    except KeyboardInterrupt:
        pass
    finally:
        if ollama_process:
            ollama_process.terminate()
            try:
                ollama_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                ollama_process.kill()
    return 0


def cmd_test(args) -> int:
    return subprocess.call([sys.executable, "-m", "pytest", "-q", *args.pytest_args], cwd=PROJECT_ROOT)


def cmd_eval(args) -> int:
    from raglemetry.evaluation.benchmark import run_benchmark

    run_benchmark()
    return 0


def cmd_ingest(args) -> int:
    from raglemetry.config import DATA_DIR
    from raglemetry.ingest import IngestError, Ingestor, write_corpus

    if not (args.git or args.logs or args.runbooks or args.metrics):
        print("Give at least one source: --git, --logs, --runbooks, or --metrics.", file=sys.stderr)
        return 1

    out = Path(args.out).expanduser() if args.out else DATA_DIR / "ingested" / "corpus.yaml"
    if out.resolve() == (DATA_DIR / "corpus.yaml").resolve():
        print("Refusing to overwrite the bundled synthetic corpus. Choose another --out.", file=sys.stderr)
        return 1

    ingestor = Ingestor()
    try:
        for repo in args.git:
            ingestor.git(Path(repo), args.max_commits)
        for path in args.logs:
            ingestor.logs(Path(path))
        for path in args.runbooks:
            ingestor.runbooks(Path(path))
        for path in args.metrics:
            ingestor.metrics(Path(path))
    except IngestError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    docs = sorted(ingestor.docs, key=lambda doc: doc.timestamp, reverse=True)
    dropped = max(0, len(docs) - args.max_docs)
    docs = docs[:args.max_docs]
    if not docs:
        print("Nothing to ingest from those sources.", file=sys.stderr)
        return 1

    write_corpus(docs, out)

    counts = Counter(doc.source_type for doc in docs)
    print(f"Wrote {len(docs)} documents to {out}")
    for source_type, count in sorted(counts.items()):
        print(f"  {source_type}: {count}")
    if dropped:
        print(f"Dropped the {dropped} oldest documents (limit {args.max_docs}).")
    if ingestor.redactions:
        print(f"Redacted {ingestor.redactions} credential-like values.")
    for warning in ingestor.warnings:
        print(f"Warning: {warning}", file=sys.stderr)
    print(f"Next: raglemetry up --corpus {out}")
    print("Evidence is sent to the model as prompt text. Use Ollama to keep it on this machine.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="raglemetry", description="Incident answers traced to evidence.")
    commands = parser.add_subparsers(dest="command", required=True)

    up = commands.add_parser("up", help="start Ollama, the model, the API, and the chat page (default)")
    up.add_argument("--port", type=int, default=8000)
    up.add_argument("--model", help=f"Ollama model (default: {DEFAULT_MODEL})")
    up.add_argument("--corpus", help="corpus file written by raglemetry ingest")
    up.add_argument("--no-ollama", action="store_true", help="do not start or use Ollama")
    up.add_argument("--no-browser", action="store_true", help="do not open the browser")
    up.set_defaults(func=cmd_up)

    test = commands.add_parser("test", help="run the test suite")
    test.add_argument("pytest_args", nargs=argparse.REMAINDER)
    test.set_defaults(func=cmd_test)

    evaluate = commands.add_parser("eval", help="run the retrieval benchmark")
    evaluate.set_defaults(func=cmd_eval)

    ingest = commands.add_parser("ingest", help="build a corpus from your git repos, logs, runbooks, and metrics")
    ingest.add_argument("--git", action="append", default=[], metavar="REPO", help="git repository")
    ingest.add_argument("--logs", action="append", default=[], metavar="PATH", help="log file or folder (.log, .txt, .out)")
    ingest.add_argument("--runbooks", action="append", default=[], metavar="PATH", help="markdown file or folder")
    ingest.add_argument("--metrics", action="append", default=[], metavar="PATH", help="JSON, JSONL, or CSV file or folder")
    ingest.add_argument("--out", help="output corpus file (default: data/ingested/corpus.yaml)")
    ingest.add_argument("--max-commits", type=int, default=200)
    ingest.add_argument("--max-docs", type=int, default=5000)
    ingest.set_defaults(func=cmd_ingest)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help")):
        argv = ["up", *argv]

    if argv and argv[0] == "test":
        return cmd_test(argparse.Namespace(pytest_args=argv[1:]))

    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
