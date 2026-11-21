"""The OpenAI-compatible client against a scripted transport: no network."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from backend.services.research.llm import (
    LLMClient,
    LLMConfig,
    LLMError,
    LLMUnavailable,
    extract_json_object,
    listed_models,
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
    assert request["model"] == "m" and request["stream"] is True
    assert request["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in request["messages"]] == ["system", "user"]
    assert (tmp_path / "llm" / "001-request.json").is_file()
    assert (tmp_path / "llm" / "001-response.json").is_file()
    assert llm.calls == 1


def test_server_errors_mean_unavailable_and_bad_replies_are_errors() -> None:
    assert client(FakeTransport([], models_status=None)).available() is False
    assert client(FakeTransport([], models_status=200)).available() is True
    missing = client(FakeTransport([], models=("llama3.1:8b",)))
    # An OpenAI-style server: a model missing from its list is only noted.
    assert missing.available() is True
    assert missing.problem and "fake-model is not listed" in missing.problem
    assert client(FakeTransport([], models_status=503)).available() is False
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


class RawTransport:
    """Answers chat requests with raw bytes, as a streaming server would."""

    def __init__(self, replies: list[tuple[int, bytes]]) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, object]] = []
        self.urls: list[str] = []

    def __call__(
        self, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        if body is None:
            return 200, b'{"data": []}'
        self.urls.append(url)
        self.requests.append(json.loads(body))
        return self.replies.pop(0)


def ollama_stream(content: str, prompt_tokens: int = 900) -> bytes:
    """Ollama's /api/chat stream: one line per piece, usage on the last."""
    half = len(content) // 2
    lines = [
        {"message": {"role": "assistant", "content": content[:half]}, "done": False},
        {"message": {"role": "assistant", "content": content[half:]}, "done": False},
        {
            "message": {"role": "assistant", "content": ""},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": prompt_tokens,
            "eval_count": 42,
        },
    ]
    return b"\n".join(json.dumps(line).encode() for line in lines) + b"\n"


def ollama(transport: RawTransport, **extra: object) -> LLMClient:
    config = LLMConfig(base_url="http://127.0.0.1:11434/v1", model="llama3.1:8b")
    return LLMClient(dataclasses.replace(config, **extra), transport=transport)  # type: ignore[arg-type]


def test_ollama_native_chat_with_schema_options_and_usage() -> None:
    transport = RawTransport([(200, ollama_stream('{"findings": []}'))])
    schema = {"type": "object", "properties": {"findings": {"type": "array"}}}
    llm = ollama(transport, num_ctx=4096)
    data = llm.complete_json("system", "user", max_tokens=1500, schema=schema)
    assert data["findings"] == []
    assert transport.urls == ["http://127.0.0.1:11434/api/chat"]
    [request] = transport.requests
    assert request["format"] == schema and request["stream"] is True
    assert request["options"] == {
        "temperature": 0.0,
        "num_predict": 1500,
        "num_ctx": 4096,
    }
    [exchange] = llm.exchanges
    assert exchange["prompt_tokens"] == 900 and exchange["completion_tokens"] == 42
    assert exchange["finish_reason"] == "stop" and exchange["cached"] is False
    assert llm.context_warnings() == []
    full = RawTransport([(200, ollama_stream('{"a": 1}', prompt_tokens=4000))])
    crowded = ollama(full, num_ctx=4096)
    crowded.complete_json("s", "u")
    assert "4000 of 4096 context tokens" in crowded.context_warnings()[0]


def test_openai_server_sent_events_are_joined() -> None:
    events = [
        {"choices": [{"delta": {"content": '{"answer"'}}]},
        {"choices": [{"delta": {"content": ": 2}"}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
    ]
    raw = b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events)
    transport = RawTransport([(200, raw + b"data: [DONE]\n\n")])
    llm = LLMClient(LLMConfig(base_url="https://example.test/v1"), transport=transport)
    assert llm.complete_json("s", "u")["answer"] == 2
    assert transport.urls == ["https://example.test/v1/chat/completions"]
    assert llm.exchanges[0]["completion_tokens"] == 5


def sse(*events: dict[str, Any]) -> bytes:
    """An OpenAI-compatible stream of server-sent events."""
    raw = b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events)
    return raw + b"data: [DONE]\n\n"


def test_reasoning_effort_goes_only_to_an_openai_compatible_server() -> None:
    """Gemini's profile turns its thinking off; Ollama's request is unchanged."""
    reply = sse({"choices": [{"delta": {"content": "{}"}, "finish_reason": "stop"}]})
    hosted = RawTransport([(200, reply)])
    config = LLMConfig(base_url="https://example.test/v1", reasoning_effort="none")
    LLMClient(config, transport=hosted).complete_json("s", "u")
    assert hosted.requests[0]["reasoning_effort"] == "none"
    plain = RawTransport([(200, reply)])
    LLMClient(
        LLMConfig(base_url="https://example.test/v1"), transport=plain
    ).complete_json("s", "u")
    assert "reasoning_effort" not in plain.requests[0]
    local = RawTransport([(200, ollama_stream("{}"))])
    ollama(local, reasoning_effort="none").complete_json("s", "u")
    assert "reasoning_effort" not in local.requests[0]
    assert "reasoning_effort" not in local.requests[0]["options"]  # type: ignore[operator]


def test_a_failed_reply_says_why_the_server_stopped() -> None:
    """Invalid JSON with "stop" is the model's format; with "length" it was cut
    off by its allowance; an empty reply cut off by "length" is a thinking
    model that spent the allowance before writing."""
    broken = RawTransport([(200, ollama_stream('{"a": [1, 2}'))])
    with pytest.raises(LLMError, match=r"invalid JSON.*\(finish reason: stop\)"):
        ollama(broken).complete_json("s", "u")
    cut = sse(
        {"choices": [{"delta": {"content": '{"a": [1, 2'}, "finish_reason": "length"}]}
    )
    with pytest.raises(
        LLMError, match=r"not return a JSON object \(finish reason: length\)"
    ):
        LLMClient(
            LLMConfig(base_url="https://example.test/v1"),
            transport=RawTransport([(200, cut)]),
        ).complete_json("s", "u")
    prose = RawTransport([(200, ollama_stream("Here is no object at all."))])
    with pytest.raises(
        LLMError, match=r"not return a JSON object \(finish reason: stop\)"
    ):
        ollama(prose).complete_json("s", "u")
    empty = sse({"choices": [{"delta": {"content": ""}, "finish_reason": "length"}]})
    with pytest.raises(LLMError, match=r"no text content \(finish reason: length\)"):
        LLMClient(
            LLMConfig(base_url="https://example.test/v1"),
            transport=RawTransport([(200, empty)]),
        ).complete_json("s", "u")


def test_a_profile_carries_its_reasoning_effort_and_the_list_sets_gemini_s() -> None:
    from backend.services.research import models

    listed = models.load_models()
    gemini = next(p for p in listed.models if p.provider == "openai")
    assert gemini.reasoning_effort == "none"
    assert models.config_for(gemini).reasoning_effort == "none"
    local = next(p for p in listed.models if p.provider == "ollama")
    assert models.config_for(local).reasoning_effort is None


def test_a_schema_the_server_refuses_is_retried_in_plain_json_mode() -> None:
    transport = RawTransport(
        [(500, b'{"error": "bad grammar"}'), (200, ollama_stream('{"a": 1}'))]
    )
    data = ollama(transport).complete_json("s", "u", schema={"type": "object"})
    assert data["a"] == 1
    assert [r["format"] for r in transport.requests] == [{"type": "object"}, "json"]


def test_a_cached_reply_answers_the_same_request_without_the_server(
    tmp_path: Path,
) -> None:
    first = RawTransport([(200, ollama_stream('{"a": 1}'))])
    llm = ollama(first)
    llm.cache_dir = tmp_path / "llm"
    assert llm.complete_json("s", "u")["a"] == 1
    again = RawTransport([])  # no reply scripted: the server must not be asked
    cached = ollama(again)
    cached.cache_dir = tmp_path / "llm"
    assert cached.complete_json("s", "u")["a"] == 1
    assert again.requests == [] and cached.exchanges[0]["cached"] is True
    other = RawTransport([(200, ollama_stream('{"a": 2}'))])
    changed = ollama(other)
    changed.cache_dir = tmp_path / "llm"
    assert changed.complete_json("s", "another prompt")["a"] == 2


def test_a_silent_server_is_unavailable_after_the_idle_timeout() -> None:
    import socket
    import threading

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    accepted: list[socket.socket] = []
    thread = threading.Thread(target=lambda: accepted.append(server.accept()[0]))
    thread.start()
    try:
        llm = LLMClient(
            LLMConfig(
                base_url=f"http://127.0.0.1:{port}/v1",
                timeout=60,
                first_token_timeout=0.3,
                api="openai",
            )
        )
        with pytest.raises(LLMUnavailable):
            llm.complete_json("s", "u")
    finally:
        thread.join(timeout=2)
        for connection in accepted:
            connection.close()
        server.close()


def test_a_reply_that_stalls_after_it_started_hits_the_idle_timeout() -> None:
    """Headers and a first line arrive, then nothing: the idle timeout, not
    the long first-token timeout, ends the call."""
    import socket
    import threading

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    accepted: list[socket.socket] = []

    def serve() -> None:
        connection, _ = server.accept()
        accepted.append(connection)
        connection.recv(65536)
        connection.sendall(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\n\r\n"
            b'{"message": {"content": "{"}, "done": false}\n'
        )

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        llm = LLMClient(
            LLMConfig(
                base_url=f"http://127.0.0.1:{port}",
                timeout=0.3,
                first_token_timeout=60,
                api="ollama",
            )
        )
        with pytest.raises(LLMUnavailable, match="no output for 0.3 s"):
            llm.complete_json("s", "u")
    finally:
        thread.join(timeout=2)
        for connection in accepted:
            connection.close()
        server.close()


def test_only_a_refused_schema_is_retried_and_stream_errors_are_reported() -> None:
    missing = RawTransport([(404, b'{"error": "model not found"}')])
    with pytest.raises(LLMError):
        ollama(missing).complete_json("s", "u", schema={"type": "object"})
    assert len(missing.requests) == 1, "a missing model is not asked twice"
    crashed = RawTransport([(500, b'{"error": "out of memory"}')])
    with pytest.raises(LLMUnavailable):
        ollama(crashed).complete_json("s", "u", schema={"type": "object"})
    assert len(crashed.requests) == 1
    broken = RawTransport(
        [(200, b'{"error": "model runner has unexpectedly stopped"}\n')]
    )
    with pytest.raises(LLMError, match="unexpectedly stopped"):
        ollama(broken).complete_json("s", "u")


def test_a_reply_kept_for_the_caller_is_cached_only_when_accepted(
    tmp_path: Path,
) -> None:
    first = ollama(RawTransport([(200, ollama_stream('{"a": 1}'))]))
    first.cache_dir = tmp_path
    first.complete_json("s", "u", store=False)
    assert not list(tmp_path.glob("*.json")), "not accepted: not cached"
    second = ollama(RawTransport([(200, ollama_stream('{"a": 1}'))]))
    second.cache_dir = tmp_path
    second.complete_json("s", "u", store=False)
    second.accept()
    assert len(list(tmp_path.glob("*.json"))) == 1
    assert not list(tmp_path.glob("*.part"))


def test_a_prompt_that_leaves_no_room_for_the_reply_is_reported() -> None:
    transport = RawTransport([(200, ollama_stream('{"a": 1}', prompt_tokens=6000))])
    llm = ollama(transport, num_ctx=8192)
    llm.complete_json("s", "u", max_tokens=3000)
    [warning] = llm.context_warnings()
    assert "6000 tokens plus up to 3000" in warning


def test_the_model_must_be_listed_and_the_probe_is_short() -> None:
    from backend.services.research.llm import (
        PROBE_TIMEOUT,
        listed_models,
        model_listed,
    )

    assert listed_models(b'{"data": [{"id": "a"}, {"id": "b:7b"}]}') == ["a", "b:7b"]
    assert listed_models(b'{"models": []}') is None
    assert listed_models(b"not json") is None
    assert model_listed("llama3.1", ["llama3.1:latest"])
    assert not model_listed("llama3.1:8b", ["llama3.1:latest"])
    real = LLMClient(LLMConfig(base_url="http://127.0.0.1:9/v1"))
    assert real.probe is not None and real.probe is not real.transport
    assert PROBE_TIMEOUT <= 5


def test_the_probe_answers_availability_and_only_ollama_must_list_the_model() -> None:
    asked: list[str] = []

    def never(url: str, headers: dict[str, str], body: bytes | None) -> Any:
        raise AssertionError("the chat transport is not used for the probe")

    def listing(*ids: str) -> Any:
        def probe(url: str, headers: dict[str, str], body: bytes | None) -> Any:
            asked.append(url)
            return 200, json.dumps({"data": [{"id": i} for i in ids]}).encode()

        return probe

    ollama = LLMConfig(base_url="http://127.0.0.1:11434", model="llama3.1")
    llm = LLMClient(ollama, transport=never, probe=listing("llama3.1:latest"))
    assert llm.available() is True
    assert asked[-1] == "http://127.0.0.1:11434/v1/models", "the /v1 root"
    assert LLMClient(ollama, transport=never, probe=listing()).available() is False
    gemini = LLMConfig(
        base_url="https://example.test/v1beta/openai", model="gemini-2.0-flash"
    )
    llm = LLMClient(gemini, transport=never, probe=listing("models/gemini-2.0-flash"))
    assert llm.available() is True and llm.problem is None
    llm = LLMClient(gemini, transport=never, probe=listing("/models/llama.gguf"))
    assert llm.available() is True, "an OpenAI-style list is only noted"
    assert llm.problem and "is not listed" in llm.problem
    assert listed_models(b'{"data": [{"name": "x"}]}') is None, "shape unknown"
