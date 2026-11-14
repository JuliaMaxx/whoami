"""The OpenAI-compatible client against a scripted transport: no network."""

from pathlib import Path

import pytest

from backend.services.research.llm import (
    LLMClient,
    LLMConfig,
    LLMError,
    LLMUnavailable,
    extract_json_object,
)

from .fakes import FakeTransport, client


def test_config_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHOAMI_LLM_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("WHOAMI_LLM_MODEL", "gpt-x")
    monkeypatch.setenv("WHOAMI_LLM_API_KEY", "secret")
    config = LLMConfig.from_env()
    assert config.base_url == "https://example.test/v1"
    assert config.model == "gpt-x" and config.api_key == "secret"
    monkeypatch.delenv("WHOAMI_LLM_BASE_URL")
    monkeypatch.delenv("WHOAMI_LLM_MODEL")
    monkeypatch.delenv("WHOAMI_LLM_API_KEY")
    default = LLMConfig.from_env()
    assert default.base_url == "http://127.0.0.1:11434/v1", "Ollama by default"
    assert default.api_key is None


def test_complete_json_sends_json_mode_and_logs_the_exchange(tmp_path: Path) -> None:
    transport = FakeTransport([(200, '```json\n{"answer": 1}\n```')])
    llm = LLMClient(
        LLMConfig(base_url="http://fake/v1", model="m", api_key="k"),
        transport=transport,
        log_dir=tmp_path / "llm",
    )
    data = llm.complete_json("system text", "user text")
    assert data["answer"] == 1 and data["_meta"]["elapsed_seconds"] >= 0
    [request] = transport.requests
    assert request["model"] == "m" and request["stream"] is False
    assert request["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in request["messages"]] == ["system", "user"]
    assert (tmp_path / "llm" / "001-request.json").is_file()
    assert (tmp_path / "llm" / "001-response.json").is_file()
    assert llm.calls == 1


def test_server_errors_mean_unavailable_and_bad_replies_are_errors() -> None:
    assert client(FakeTransport([], models_status=None)).available() is False
    assert client(FakeTransport([], models_status=200)).available() is True
    with pytest.raises(LLMUnavailable):
        client(FakeTransport([(503, "down")])).complete_json("s", "u")
    with pytest.raises(LLMError):
        client(FakeTransport([(400, "bad request")])).complete_json("s", "u")
    with pytest.raises(LLMError):
        client(FakeTransport([(200, "no json here")])).complete_json("s", "u")
    with pytest.raises(LLMError):
        client(FakeTransport([(200, "[1, 2]")])).complete_json("s", "u")


def test_extract_json_object_tolerates_prose_around_the_object() -> None:
    assert extract_json_object('Sure! {"a": {"b": [1]}} Done.') == {"a": {"b": [1]}}
    with pytest.raises(LLMError):
        extract_json_object("{not json}")
