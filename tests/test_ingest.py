import os
import subprocess

import pytest
import yaml

from raglemetry import cli
from raglemetry.corpus import loader
from raglemetry.ingest import IngestError, Ingestor, scrub, write_corpus


def make_repo(path):
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Ada", "GIT_AUTHOR_EMAIL": "ada@example.com",
        "GIT_COMMITTER_NAME": "Ada", "GIT_COMMITTER_EMAIL": "ada@example.com",
    }
    run = lambda *args: subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, env=env)
    path.mkdir()
    run("init", "-q")
    (path / "cache.py").write_text("evict = 0.8\n")
    run("add", ".")
    run("commit", "-q", "-m", "Add aggressive cache eviction", "-m", "Evict at 80% memory")
    return path


def test_scrub_redacts_credentials_and_keeps_plain_text():
    text = "login password=hunter2 Authorization: Bearer abcdef123456 key sk-abcdefghijklmnop1234 ok"
    cleaned, count = scrub(text)

    assert "hunter2" not in cleaned and "abcdef123456" not in cleaned and "sk-abcdefghijklmnop1234" not in cleaned
    assert count == 3
    assert scrub("connection pool exhausted at 450/500")[1] == 0


def test_git_commits_become_documents(tmp_path):
    ingestor = Ingestor()
    ingestor.git(make_repo(tmp_path / "repo"))

    doc = ingestor.docs[0]
    assert doc.source_type == "git_commit"
    assert "Add aggressive cache eviction" in doc.content and "cache.py" in doc.content
    assert doc.metadata["author"] == "Ada"


def test_git_rejects_non_repository(tmp_path):
    with pytest.raises(IngestError):
        Ingestor().git(tmp_path)


def test_logs_are_chunked_with_timestamps_and_severity(tmp_path):
    lines = [f"2024-11-18 10:30:{i:02d} INFO request ok" for i in range(25)]
    lines[3] = "2024-11-18 10:30:03 ERROR pool exhausted password=swordfish"
    (tmp_path / "app.log").write_text("\n".join(lines))

    ingestor = Ingestor()
    ingestor.logs(tmp_path)

    assert len(ingestor.docs) == 2
    first = next(doc for doc in ingestor.docs if doc.id.endswith("_0001"))
    assert first.timestamp.year == 2024 and first.metadata["severity"] == "error"
    assert "swordfish" not in first.content
    assert ingestor.redactions == 1


def test_runbooks_split_by_heading(tmp_path):
    (tmp_path / "pool.md").write_text("# Pool saturation\nCheck pg_stat_activity.\n\n## Remediation\nRestart pgpool.\n")

    ingestor = Ingestor()
    ingestor.runbooks(tmp_path)

    assert [doc.source_type for doc in ingestor.docs] == ["runbook", "runbook"]
    assert "Remediation" in ingestor.docs[1].content


def test_metrics_from_csv_json_and_bad_file(tmp_path):
    (tmp_path / "pool.csv").write_text("timestamp,active,size\n2024-11-18T10:30:00Z,450,500\n")
    (tmp_path / "cpu.json").write_text('{"samples": [{"ts": 1731925800, "cpu": 85}]}')
    (tmp_path / "broken.json").write_text("{not json")

    ingestor = Ingestor()
    ingestor.metrics(tmp_path)

    assert len(ingestor.docs) == 2
    assert any("active: 450" in doc.content for doc in ingestor.docs)
    assert len(ingestor.warnings) == 1


def test_written_corpus_loads_through_the_real_loader(tmp_path, monkeypatch):
    ingestor = Ingestor()
    ingestor.git(make_repo(tmp_path / "repo"))
    out = tmp_path / "out" / "corpus.yaml"
    write_corpus(ingestor.docs, out)

    monkeypatch.setattr(loader, "CORPUS_FILE", out)
    docs = loader.load_corpus()

    assert docs[0].id == ingestor.docs[0].id
    assert docs[0].timestamp == ingestor.docs[0].timestamp
    assert yaml.safe_load(out.read_text())["corpus"][0]["source_type"] == "git_commit"


def test_cli_ingest_writes_corpus_and_refuses_bundled_one(tmp_path, capsys):
    repo = make_repo(tmp_path / "repo")
    out = tmp_path / "corpus.yaml"

    assert cli.main(["ingest", "--git", str(repo), "--out", str(out)]) == 0
    assert out.exists() and "Wrote 1 documents" in capsys.readouterr().out

    from raglemetry.config import DATA_DIR

    assert cli.main(["ingest", "--git", str(repo), "--out", str(DATA_DIR / "corpus.yaml")]) == 1
    assert cli.main(["ingest"]) == 1


def test_ollama_model_matching():
    tags = {"models": [{"name": "mistral:latest"}, {"name": "llama3.2:3b"}]}

    assert cli.ollama_has_model(tags, "mistral")
    assert cli.ollama_has_model(tags, "llama3.2:3b")
    assert not cli.ollama_has_model(tags, "llama3.2")
    assert not cli.ollama_has_model({}, "mistral")


def test_bare_flags_route_to_up(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "cmd_up", lambda args: seen.update(port=args.port) or 0)

    assert cli.main(["--port", "9100"]) == 0
    assert seen["port"] == 9100
