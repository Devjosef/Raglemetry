from raglemetry.generation.ollama import OllamaProvider


class FakeResponse:
    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"response": "ok [evidence_1]"}


def test_ollama_sends_temperature_inside_options(monkeypatch):
    sent = {}

    def fake_post(url, json, timeout):
        sent.update(url=url, body=json)
        return FakeResponse()

    monkeypatch.setattr("raglemetry.generation.ollama.requests.post", fake_post)
    result = OllamaProvider(base_url="http://example:11434", model="mistral").generate("prompt")

    assert sent["url"] == "http://example:11434/api/generate"
    assert "temperature" not in sent["body"]
    assert sent["body"]["options"]["temperature"] <= 0.3
    assert result.text == "ok [evidence_1]"
