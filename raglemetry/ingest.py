import csv
import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

import yaml

from raglemetry.types import EvidenceDoc

MAX_CONTENT_CHARS = 1500
LOG_CHUNK_LINES = 20
MAX_LOG_LINES = 10000
MAX_LINE_CHARS = 1000
METRIC_CHUNK_ROWS = 15
MAX_METRIC_ROWS = 5000
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 500

LOG_SUFFIXES = {".log", ".txt", ".out"}
RUNBOOK_SUFFIXES = {".md", ".markdown"}
METRIC_SUFFIXES = {".json", ".jsonl", ".csv"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__"}
TIMESTAMP_KEYS = ("timestamp", "time", "ts", "date", "datetime", "@timestamp")

TIMESTAMP_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)
ERROR_PATTERN = re.compile(r"\b(FATAL|CRITICAL|ERROR|Traceback|Exception)\b")
WARN_PATTERN = re.compile(r"\bWARN(?:ING)?\b")
CONTINUATION_PATTERN = re.compile(r"^(?:\s+|\.{3}\s+\d+\s+more|Caused by:)")

SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), "[REDACTED]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED]"),
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\1\2[REDACTED]",
    ),
]


class IngestError(Exception):
    pass


def scrub(text: str) -> Tuple[str, int]:
    total = 0
    for pattern, replacement in SECRET_PATTERNS:
        text, count = pattern.subn(replacement, text)
        total += count
    return text, total


def _utc(moment: datetime) -> datetime:
    return moment.astimezone(timezone.utc)


def _parse_timestamp(value) -> Optional[datetime]:
    try:
        if isinstance(value, (int, float)):
            seconds = value / 1000 if value > 1e11 else value
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        text = str(value).strip().replace(" ", "T", 1).replace("Z", "+00:00")
        return _utc(datetime.fromisoformat(text))
    except (ValueError, OverflowError, OSError):
        return None


def _file_time(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower() or "item"


def _walk(path: Path, suffixes: set) -> Iterator[Tuple[Path, str]]:
    path = Path(path).expanduser()
    if not path.exists():
        raise IngestError(f"{path} does not exist")

    if path.is_file():
        yield path, path.name
        return

    files = [
        item
        for item in sorted(path.rglob("*"))
        if item.is_file()
        and item.suffix.lower() in suffixes
        and not (set(item.relative_to(path).parts[:-1]) & SKIP_DIRS)
    ]
    for item in files[:MAX_FILES]:
        yield item, str(item.relative_to(path))


def _read_text(path: Path) -> str:
    size = path.stat().st_size
    with open(path, "rb") as handle:
        if size > MAX_FILE_BYTES:
            handle.seek(-MAX_FILE_BYTES, 2)
            handle.readline()
        return handle.read().decode("utf-8", errors="replace")


def _chunks(items: list, size: int) -> Iterator[list]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _group_log_entries(lines: List[str]) -> List[str]:
    entries: List[str] = []
    for line in lines:
        if CONTINUATION_PATTERN.match(line) and entries:
            entries[-1] = f"{entries[-1]}\n{line}"
        else:
            entries.append(line)
    return entries


def _split_markdown(text: str) -> List[str]:
    pieces = []
    for section in re.split(r"(?m)^(?=#{1,3} )", text):
        section = section.strip()
        if not section:
            continue
        current = ""
        for paragraph in re.split(r"\n\s*\n", section):
            if current and len(current) + len(paragraph) + 2 > MAX_CONTENT_CHARS:
                pieces.append(current)
                current = ""
            current = f"{current}\n\n{paragraph}" if current else paragraph
        if current:
            pieces.append(current)
    return pieces


def _read_rows(path: Path) -> List[Dict[str, str]]:
    suffix = path.suffix.lower()
    text = _read_text(path)

    if suffix == ".csv":
        rows = list(csv.DictReader(text.splitlines()))
    elif suffix == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    else:
        data = json.loads(text)
        if isinstance(data, dict):
            nested = next(
                (value for value in data.values() if isinstance(value, list) and value and isinstance(value[0], dict)),
                None,
            )
            rows = nested if nested is not None else [data]
        else:
            rows = data

    return [
        {str(key): value if isinstance(value, str) else json.dumps(value) for key, value in row.items()}
        for row in rows
        if isinstance(row, dict)
    ]


class Ingestor:
    def __init__(self):
        self.docs: List[EvidenceDoc] = []
        self.redactions = 0
        self.warnings: List[str] = []
        self._ids: Counter = Counter()

    def _add(self, doc_id: str, source_type: str, timestamp: datetime, content: str, metadata: Dict[str, str]):
        content, redacted = scrub(content.strip())
        content = content[:MAX_CONTENT_CHARS].strip()
        if not content:
            return

        clean_metadata = {}
        for key, value in metadata.items():
            clean_value, count = scrub(str(value))
            clean_metadata[key] = clean_value
            redacted += count
        self.redactions += redacted

        self._ids[doc_id] += 1
        if self._ids[doc_id] > 1:
            doc_id = f"{doc_id}_{self._ids[doc_id]}"

        self.docs.append(
            EvidenceDoc(
                id=doc_id,
                source_type=source_type,
                timestamp=_utc(timestamp),
                content=content,
                metadata=clean_metadata,
            )
        )

    def git(self, repo: Path, max_commits: int = 200):
        repo = Path(repo).expanduser()
        if not (repo / ".git").exists():
            raise IngestError(f"{repo} is not a git repository")

        try:
            output = subprocess.run(
                [
                    "git", "-C", str(repo), "log", f"--max-count={int(max_commits)}", "--name-only",
                    "--format=%x1e%H%x1f%an%x1f%aI%x1f%s%x1f%b%x1f",
                ],
                capture_output=True, text=True, check=True, timeout=60,
            ).stdout
        except FileNotFoundError:
            raise IngestError("git is not installed")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            raise IngestError(f"git log failed for {repo}: {error}")

        for record in output.split("\x1e")[1:]:
            fields = record.split("\x1f", 5)
            if len(fields) != 6:
                continue
            sha, author, date, subject, body, files = fields
            timestamp = _parse_timestamp(date)
            if timestamp is None:
                continue

            changed = [name for name in files.strip().splitlines() if name]
            shown = ", ".join(changed[:20]) + (f" (+{len(changed) - 20} more)" if len(changed) > 20 else "")
            content = (
                f"Commit: {sha[:16]} (repo: {repo.resolve().name})\n"
                f"Author: {author}\nDate: {date}\nMessage: {subject}\n{body.strip()}\n"
                f"Files changed: {shown or 'none'}"
            )
            self._add(f"commit_{sha[:12]}", "git_commit", timestamp, content, {"repo": repo.resolve().name, "author": author})

    def logs(self, path: Path):
        for file, rel in _walk(path, LOG_SUFFIXES):
            lines = [line[:MAX_LINE_CHARS] for line in _read_text(file).splitlines()][-MAX_LOG_LINES:]
            entries = _group_log_entries(lines)
            fallback = _file_time(file)

            for number, chunk in enumerate(_chunks(entries, LOG_CHUNK_LINES), 1):
                text = "\n".join(chunk)
                found = TIMESTAMP_PATTERN.search(text)
                timestamp = (_parse_timestamp(found.group(0)) if found else None) or fallback
                severity = "error" if ERROR_PATTERN.search(text) else "warning" if WARN_PATTERN.search(text) else "info"
                self._add(
                    f"log_{_slug(rel)}_{number:04d}", "application_log", timestamp, text,
                    {"file": rel, "severity": severity},
                )

    def runbooks(self, path: Path):
        for file, rel in _walk(path, RUNBOOK_SUFFIXES):
            fallback = _file_time(file)
            for number, piece in enumerate(_split_markdown(_read_text(file)), 1):
                heading = re.match(r"#{1,3} (.+)", piece)
                title = heading.group(1).strip() if heading else file.stem
                self._add(
                    f"runbook_{_slug(rel)}_{number:02d}", "runbook", fallback,
                    f"Runbook: {title}\n{piece}", {"file": rel},
                )

    def metrics(self, path: Path):
        for file, rel in _walk(path, METRIC_SUFFIXES):
            try:
                rows = _read_rows(file)[-MAX_METRIC_ROWS:]
            except (ValueError, csv.Error) as error:
                self.warnings.append(f"skipped {rel}: {error}")
                continue

            fallback = _file_time(file)
            for number, chunk in enumerate(_chunks(rows, METRIC_CHUNK_ROWS), 1):
                timestamp = next(
                    (
                        parsed
                        for key, value in chunk[0].items()
                        if key.lower() in TIMESTAMP_KEYS
                        for parsed in [_parse_timestamp(value)]
                        if parsed
                    ),
                    fallback,
                )
                body = "\n".join(" | ".join(f"{k}: {v}" for k, v in row.items()) for row in chunk)
                self._add(
                    f"metric_{_slug(rel)}_{number:04d}", "database_telemetry", timestamp,
                    f"Metrics: {rel}\n{body}", {"file": rel},
                )


class _BlockDumper(yaml.SafeDumper):
    pass


_BlockDumper.add_representer(
    str,
    lambda dumper, value: dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None),
)


def write_corpus(docs: List[EvidenceDoc], out: Path) -> None:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    items = [
        {
            "id": doc.id,
            "source_type": doc.source_type,
            "timestamp": _utc(doc.timestamp).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "content": doc.content,
            "metadata": {key: str(value) for key, value in doc.metadata.items()},
        }
        for doc in docs
    ]
    with open(out, "w") as handle:
        yaml.dump(
            {"corpus": items}, handle, Dumper=_BlockDumper, sort_keys=False, allow_unicode=True, width=1000
        )