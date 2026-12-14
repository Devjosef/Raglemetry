from fastapi.testclient import TestClient

from raglemetry import api
from raglemetry.generation.provider import LLMProvider, LLMResponse


class StubProvider(LLMProvider):
    model = "stub-model"

    def generate(self, prompt: str) -> LLMResponse:
        return LLMResponse(text="Pool saturated [evidence_1, evidence_9] per evidence_2.", model=self.model, latency_ms=5.0)

    def health_check(self) -> bool:
        return True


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
    assert [item["label"] for item in data["evidence"]] == [f"evidence_{i}" for i in range(1, len(data["evidence"]) + 1)]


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