import json

from fastapi.testclient import TestClient

from raglemetry import api
from raglemetry.generation.provider import LLMProvider, LLMResponse
from raglemetry.prompt import normalize_citations


class StubProvider(LLMProvider):
    model = "stub-model"

    def generate(self, prompt: str) -> LLMResponse:
        return LLMResponse(
            text="Pool saturated [evidence_1, evidence_9] per evidence_2.",
            model=self.model,
            latency_ms=5.0,
        )

    def health_check(self) -> bool:
        return True


class StreamingStubProvider(StubProvider):
    def __init__(self, chunks=None, fail_mid_stream: bool = False):
        self._chunks = chunks if chunks is not None else [
            "Pool saturated ",
            "[evidence_1, evidence_9] ",
            "per evidence_2.",
        ]
        self._fail_mid_stream = fail_mid_stream

    def generate_stream(self, prompt: str):
        for chunk in self._chunks:
            yield chunk
        if self._fail_mid_stream:
            raise RuntimeError("stream interrupted")


def make_client(monkeypatch, provider):
    monkeypatch.setattr("raglemetry.pipeline.get_provider", lambda: provider)
    api.chat_limiter._hits.clear()
    return TestClient(api.app)


def test_chat_returns_answer_with_checked_citations(monkeypatch):
    with make_client(monkeypatch, StubProvider()) as client:
        response = client.post("/api/chat", json={"question": "database connection pool"})

    data = response.json()
    assert response.status_code == 200
    assert data["ok"] is True
    assert data["model"] == "stub-model"
    assert data["citations"]["valid"] == ["evidence_1", "evidence_2"]
    assert data["citations"]["hallucinated"] == ["evidence_9"]
    assert [item["label"] for item in data["evidence"]] == [
        f"evidence_{i}" for i in range(1, len(data["evidence"]) + 1)
    ]


def test_chat_stream_returns_ndjson_deltas_and_done_event(monkeypatch):
    provider = StreamingStubProvider()
    with make_client(monkeypatch, provider) as client:
        with client.stream(
            "POST",
            "/api/chat",
            json={"question": "database connection pool", "stream": True},
        ) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("application/x-ndjson")
            events = [json.loads(line) for line in response.iter_lines() if line]

    deltas = [ev["text"] for ev in events if ev["type"] == "delta"]
    done_events = [ev for ev in events if ev["type"] == "done"]

    assert deltas == provider._chunks
    assert len(done_events) == 1

    done = done_events[0]
    expected_answer = normalize_citations("".join(provider._chunks).strip())
    assert done["ok"] is True
    assert done["model"] == "stub-model"
    assert done["answer"] == expected_answer
    assert done["citations"]["valid"] == ["evidence_1", "evidence_2"]
    assert done["citations"]["hallucinated"] == ["evidence_9"]
    assert done["verification"]["unknown_ids"] == ["evidence_9"]
    assert isinstance(done["latency_ms"], float)
    assert done["evidence"]


def test_chat_stream_emits_error_event_on_provider_failure(monkeypatch):
    provider = StreamingStubProvider(chunks=["partial "], fail_mid_stream=True)
    with make_client(monkeypatch, provider) as client:
        with client.stream(
            "POST",
            "/api/chat",
            json={"question": "database connection pool", "stream": True},
        ) as response:
            assert response.status_code == 200
            events = [json.loads(line) for line in response.iter_lines() if line]

    assert [ev["type"] for ev in events] == ["delta", "error"]
    assert "stream interrupted" in events[-1]["error"]


def test_chat_stream_falls_back_when_provider_lacks_generate_stream(monkeypatch):
    with make_client(monkeypatch, StubProvider()) as client:
        response = client.post(
            "/api/chat",
            json={"question": "database connection pool", "stream": True},
        )

    data = response.json()
    assert response.status_code == 200
    assert "content-type" in response.headers
    assert response.headers["content-type"].startswith("application/json")
    assert data["ok"] is True
    assert data["model"] == "stub-model"


def test_chat_without_provider_is_not_ok(monkeypatch):
    with make_client(monkeypatch, None) as client:
        data = client.post("/api/chat", json={"question": "database connection pool"}).json()
        health = client.get("/api/health").json()

    assert data["ok"] is False
    assert data["model"] == "retrieval-only"
    assert data["evidence"]
    assert health == {"provider": "none", "model": None}


def test_chat_rejects_empty_and_oversized_questions(monkeypatch):
    with make_client(monkeypatch, StubProvider()) as client:
        assert client.post("/api/chat", json={"question": ""}).status_code == 422
        assert client.post("/api/chat", json={"question": "x" * 1001}).status_code == 422


def test_request_key_header_is_not_forwarded_server_side(monkeypatch):
    with make_client(monkeypatch, None) as client:
        response = client.post(
            "/api/chat",
            json={"question": "database connection pool"},
            headers={"X-OpenRouter-Key": "sk-or-test"},
        )

    data = response.json()
    assert response.status_code == 200
    assert data["model"] == "retrieval-only"
    assert data["ok"] is False


def test_chat_enforces_per_ip_rate_limit(monkeypatch):
    monkeypatch.setattr(api.chat_limiter, "max_requests", 2)
    with make_client(monkeypatch, None) as client:
        assert client.post("/api/chat", json={"question": "q1"}).status_code == 200
        assert client.post("/api/chat", json={"question": "q2"}).status_code == 200
        limited = client.post("/api/chat", json={"question": "q3"})

    assert limited.status_code == 429


def test_docs_index_follows_the_explicit_order_and_serves_markdown():
    client = TestClient(api.app)
    pages = client.get("/api/docs").json()

    assert [page["slug"] for page in pages] == ["start-here", "how-it-works", "why", "your-data", "running-it"]
    assert pages[0]["title"] == "Start here" and pages[0]["file"] == "start-here.md"
    assert all(page["title"] for page in pages)

    markdown = client.get(f"/docs-src/{pages[0]['file']}")
    assert markdown.status_code == 200 and markdown.text.startswith("# Start here")
    assert client.get("/docs-src/../README.MD").status_code == 404
    assert client.get("/docs.html").status_code == 200


def test_every_doc_link_points_to_a_listed_page_and_no_doc_is_unlisted():
    import re

    client = TestClient(api.app)
    pages = client.get("/api/docs").json()
    files = {page["file"] for page in pages}

    for page in pages:
        text = client.get(f"/docs-src/{page['file']}").text
        for target in re.findall(r"\]\(([a-z0-9-]+\.md)\)", text):
            assert target in files, f"{page['file']} links to missing {target}"

    assert {path.name for path in api.DOCS_DIR.glob("*.md")} == files