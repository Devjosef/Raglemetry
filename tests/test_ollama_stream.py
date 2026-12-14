import json
from unittest.mock import MagicMock, patch
import pytest
import requests

from raglemetry.generation.ollama import OllamaProvider


def _make_stream_response(lines: list[str], status_code: int = 200):
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.raise_for_status = MagicMock()
    mock_resp.iter_lines.return_value = iter(lines)

    cm = MagicMock()
    cm.__enter__.return_value = mock_resp
    cm.__exit__.return_value = None
    return cm


def test_generate_stream_yields_chunks_and_stops_on_done():
    ndjson_lines = [
        json.dumps({"response": "Database ", "done": False}),
        json.dumps({"response": "index missing ", "done": False}),
        json.dumps({"response": "[evidence_2].", "done": False}),
        json.dumps({"response": "", "done": True, "prompt_eval_count": 40, "eval_count": 12}),
        json.dumps({"response": "ignored after done", "done": False}),
    ]
    cm = _make_stream_response(ndjson_lines)

    with patch("raglemetry.generation.ollama.requests.post", return_value=cm) as mock_post:
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        chunks = list(provider.generate_stream("test prompt"))

    assert chunks == ["Database ", "index missing ", "[evidence_2]."]
    mock_post.assert_called_once()
    _, kwargs = mock_post.call_args
    assert kwargs["json"]["stream"] is True
    assert kwargs["json"]["model"] == "qwen2.5-coder:7b"
    assert kwargs["stream"] is True


def test_generate_stream_skips_empty_lines():
    ndjson_lines = [
        "",
        json.dumps({"response": "Hello", "done": False}),
        "",
        json.dumps({"response": "", "done": True}),
    ]
    cm = _make_stream_response(ndjson_lines)

    with patch("raglemetry.generation.ollama.requests.post", return_value=cm):
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        assert list(provider.generate_stream("hi")) == ["Hello"]


def test_generate_stream_malformed_json_raises_runtime_error():
    ndjson_lines = [
        json.dumps({"response": "partial ", "done": False}),
        "{bad json line",
    ]
    cm = _make_stream_response(ndjson_lines)

    with patch("raglemetry.generation.ollama.requests.post", return_value=cm):
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        with pytest.raises(RuntimeError, match="Ollama returned malformed stream JSON") as exc_info:
            list(provider.generate_stream("test prompt"))

    assert "{bad json line" in str(exc_info.value)


def test_generate_stream_non_object_json_raises_runtime_error():
    ndjson_lines = [json.dumps(["not", "an", "object"])]
    cm = _make_stream_response(ndjson_lines)

    with patch("raglemetry.generation.ollama.requests.post", return_value=cm):
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        with pytest.raises(RuntimeError, match="unexpected non-object stream payload"):
            list(provider.generate_stream("test prompt"))


def test_generate_stream_timeout_raises_timeout_error():
    with patch(
        "raglemetry.generation.ollama.requests.post",
        side_effect=requests.exceptions.Timeout("timed out"),
    ):
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        with pytest.raises(TimeoutError, match="Ollama timed out."):
            list(provider.generate_stream("slow prompt"))


def test_generate_stream_connection_error_raises_runtime_error():
    with patch(
        "raglemetry.generation.ollama.requests.post",
        side_effect=requests.exceptions.ConnectionError("refused"),
    ):
        provider = OllamaProvider(base_url="http://127.0.0.1:11434", model="qwen2.5-coder:7b")
        with pytest.raises(RuntimeError, match="Ollama unavailable at http://127.0.0.1:11434."):
            list(provider.generate_stream("test prompt"))


def test_generate_stream_http_error_raises_runtime_error():
    mock_resp = MagicMock()
    http_err = requests.exceptions.HTTPError(
        "500 Server Error",
        response=MagicMock(status_code=500, text="model error"),
    )
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.raise_for_status.side_effect = http_err

    with patch("raglemetry.generation.ollama.requests.post", return_value=mock_resp):
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5-coder:7b")
        with pytest.raises(RuntimeError, match="Ollama returned HTTP 500: model error"):
            list(provider.generate_stream("test prompt"))