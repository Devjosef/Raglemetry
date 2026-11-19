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
    assert data["evidence"]
    assert health == {"provider": "none", "model": None}


def test_chat_rejects_empty_and_oversized_questions(monkeypatch):
    with make_client(monkeypatch, StubProvider()) as client:
        assert client.post("/api/chat", json={"question": ""}).status_code == 422
        assert client.post("/api/chat", json={"question": "x" * 1001}).status_code == 422


def test_request_key_selects_openrouter_provider(monkeypatch):
    used = {}

    class FakeOpenRouter(StubProvider):
        def __init__(self, api_key):
            used["key"] = api_key
            self.model = "openrouter-model"

    monkeypatch.setattr(api, "OpenRouterProvider", FakeOpenRouter)
    with make_client(monkeypatch, None) as client:
        data = client.post(
            "/api/chat",
            json={"question": "database connection pool"},
            headers={"X-OpenRouter-Key": " sk-or-test "},
        ).json()

    assert used["key"] == "sk-or-test"
    assert data["model"] == "openrouter-model"
    assert data["ok"] is True
