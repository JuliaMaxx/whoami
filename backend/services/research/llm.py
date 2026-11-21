"""A small chat client for Ollama's native API or any OpenAI-compatible server.

Ollama (the default, recognised by its port 11434 or ``WHOAMI_LLM_API=ollama``)
is called on ``/api/chat`` with the reply's JSON schema as ``format``, so the
server keeps the reply to that shape, and with ``num_ctx`` and ``num_predict``
set per call. Any other server gets ``/chat/completions`` in JSON mode.

Replies are streamed. Two waits are bounded, never the whole call: the first
output (``first_token_timeout``: loading the model and reading the prompt,
which Ollama does before it sends anything) and each later gap (``timeout``),
so a slow model that keeps writing is never cut off. Every exchange is written
to the run folder with its token counts, and with ``cache_dir`` a reply is
kept under the SHA-256 of its endpoint and exact request once the caller
accepts it: asking the same model the same thing again (a re-run, ``research
resume``) costs nothing.

A run's ``cancel`` event is checked before every call and on every streamed
line; closing the stream stops Ollama writing. While the model is still
loading or reading the prompt nothing arrives to check, so a cancel takes
effect at its first output."""

import hashlib
import json
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .cancel import CANCELLED, RunCancelled

Transport = Callable[[str, dict[str, str], bytes | None], tuple[int, bytes]]
"""(url, headers, body or None for GET) -> (status, body). A streamed body is
returned whole once the stream ends; tests pass a fake."""

Api = Literal["ollama", "openai"]
OLLAMA_PORT = ":11434"
CONTEXT_WARNING = 0.9  # a prompt using this share of num_ctx is reported
PROBE_TIMEOUT = 5.0  # seconds for the availability check


class LLMError(RuntimeError):
    """The endpoint answered, but not with something usable."""


class LLMUnavailable(LLMError):
    """No endpoint, a connection failure, a silent server or a server error."""


def _api(base_url: str) -> Api:
    chosen = os.environ.get("WHOAMI_LLM_API", "").strip().lower()
    if chosen in ("ollama", "openai"):
        return chosen  # type: ignore[return-value]
    return "ollama" if OLLAMA_PORT in base_url else "openai"


@dataclass(frozen=True)
class LLMConfig:
    base_url: str = "http://127.0.0.1:11434/v1"
    # Chosen by measurement (curation/measurements.md, Stage 4): the clearest
    # and most accurate text of four local models, at the speed of an 8B one.
    model: str = "qwen2.5:7b"
    api_key: str | None = None
    timeout: float = 300.0  # seconds between two pieces of output
    first_token_timeout: float = 1800.0  # model loading and prompt reading
    # 0: the same prompt gives the same draft, so measured runs differ only
    # by what was changed on purpose (the model, in the comparison).
    temperature: float = 0.0
    api: Api | None = None  # None: Ollama when the URL has its port
    num_ctx: int = 16384  # Ollama's context window per call: prompt and reply
    keep_alive: str = "30m"  # Ollama keeps the model loaded between calls
    # OpenAI-compatible servers only, from the model profile: "none" turns
    # Gemini 2.5 Flash's thinking off, whose tokens would otherwise come out
    # of the same allowance as the reply (``max_tokens``).
    reasoning_effort: str | None = None

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls(
            base_url=os.environ.get("WHOAMI_LLM_BASE_URL", cls.base_url).rstrip("/"),
            model=os.environ.get("WHOAMI_LLM_MODEL", cls.model),
            api_key=os.environ.get("WHOAMI_LLM_API_KEY") or None,
            timeout=float(os.environ.get("WHOAMI_LLM_TIMEOUT", cls.timeout)),
            first_token_timeout=float(
                os.environ.get(
                    "WHOAMI_LLM_FIRST_TOKEN_TIMEOUT", cls.first_token_timeout
                )
            ),
            num_ctx=int(os.environ.get("WHOAMI_LLM_NUM_CTX", cls.num_ctx)),
        )

    @property
    def endpoint_api(self) -> Api:
        return self.api or _api(self.base_url)

    @property
    def chat_url(self) -> str:
        if self.endpoint_api == "ollama":
            root = re.sub(r"/v1$", "", self.base_url.rstrip("/"))
            return f"{root}/api/chat"
        return f"{self.base_url}/chat/completions"


def urllib_transport(
    timeout: float,
    first_token_timeout: float,
    should_stop: Callable[[], bool] | None = None,
) -> Transport:
    """Plain HTTP. Up to ``first_token_timeout`` for the response to start,
    then ``timeout`` for every later wait, so a streamed reply may take as long
    as the model keeps writing. ``should_stop`` is asked on every streamed
    line; when it says yes the stream is closed and ``RunCancelled`` raised."""

    def send(
        url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        request = Request(
            url, data=body, headers=headers, method="POST" if body else "GET"
        )
        first = first_token_timeout if body else timeout
        try:
            response = urlopen(request, timeout=first)
        except HTTPError as error:
            response = error
        except (URLError, OSError, HTTPException) as error:
            raise LLMUnavailable(
                f"{url}: nothing within {first:g} s, or {error}"
            ) from error
        _set_timeout(response, timeout)
        chunks: list[bytes] = []
        try:
            with response:
                for line in response:
                    if should_stop is not None and should_stop():
                        raise RunCancelled(CANCELLED)  # leaving closes the stream
                    chunks.append(line)
        except (OSError, HTTPException) as error:
            raise LLMUnavailable(
                f"{url}: no output for {timeout:g} s ({error})"
            ) from error
        return response.status, b"".join(chunks)

    return send


def _set_timeout(response: Any, seconds: float) -> None:
    """The socket timeout for the rest of a response that has started."""
    try:
        response.fp.raw._sock.settimeout(seconds)
    except AttributeError:  # another HTTP stack: the first timeout stays
        pass


def extract_json_object(text: str) -> dict[str, Any]:
    """The first JSON object in a model reply, with or without code fences."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", stripped)
    start, end = stripped.find("{"), stripped.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("the model did not return a JSON object")
    try:
        data = json.loads(stripped[start : end + 1])
    except json.JSONDecodeError as error:
        raise LLMError(f"the model returned invalid JSON: {error}") from error
    if not isinstance(data, dict):
        raise LLMError("the model returned JSON that is not an object")
    return data


@dataclass
class Reply:
    """The text of one completion and what the server said about it."""

    content: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    finish_reason: str | None = None
    # Ollama's own timing of the call, in seconds: loading the model, reading
    # the prompt and writing the reply (None from other servers).
    load_seconds: float | None = None
    prompt_seconds: float | None = None
    write_seconds: float | None = None


def listed_models(raw: bytes) -> list[str] | None:
    """The model ids of an OpenAI-style ``/models`` answer (Ollama's ``/v1``
    has the same shape); None when the answer has no such list."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None
    ids = [str(row["id"]) for row in rows if isinstance(row, dict) and "id" in row]
    return ids if ids or not rows else None  # rows without ids: shape unknown


def model_listed(model: str, listed: list[str]) -> bool:
    """Exact, Ollama's implicit tag ("llama3.1" is "llama3.1:latest"), or
    Gemini's "models/" prefix."""
    names = {name.removeprefix("models/") for name in listed}
    return model.removeprefix("models/") in names or (
        ":" not in model and f"{model}:latest" in names
    )


def _refused_schema(status: int, raw: bytes) -> bool:
    """The server could not use the schema as a format: a 400 or 422, or a
    server error that names the format, schema or grammar."""
    if status in (400, 422):
        return True
    return status >= 500 and bool(
        re.search(rb"format|schema|grammar", raw, re.IGNORECASE)
    )


def _json_lines(raw: bytes) -> list[dict[str, Any]]:
    objects = []
    for line in raw.splitlines():
        text = line.decode("utf-8", errors="replace").strip()
        if text.startswith("data:"):
            text = text[5:].strip()
        if not text or text == "[DONE]":
            continue
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            objects.append(value)
    return objects


def _seconds(nanoseconds: object) -> float | None:
    """Ollama's durations are nanoseconds."""
    if isinstance(nanoseconds, (int, float)) and nanoseconds > 0:
        return round(nanoseconds / 1e9, 3)
    return None


def parse_reply(raw: bytes) -> Reply:
    """A reply in any of the shapes the client may receive: Ollama's streamed
    lines or single object, OpenAI's server-sent events or single object."""
    try:
        whole = json.loads(raw)
    except ValueError:
        whole = None
    chunks = [whole] if isinstance(whole, dict) else _json_lines(raw)
    if not chunks:
        raise LLMError("unexpected completion shape: no JSON in the reply")
    for chunk in chunks:
        if chunk.get("error"):
            raise LLMError(f"the model endpoint reported: {chunk['error']}"[:500])
    reply = Reply(content="")
    parts: list[str] = []
    try:
        for chunk in chunks:
            if "message" in chunk:  # Ollama
                parts.append(chunk["message"].get("content") or "")
                if chunk.get("done"):
                    reply.prompt_tokens = chunk.get("prompt_eval_count")
                    reply.completion_tokens = chunk.get("eval_count")
                    reply.finish_reason = chunk.get("done_reason")
                    reply.load_seconds = _seconds(chunk.get("load_duration"))
                    reply.prompt_seconds = _seconds(chunk.get("prompt_eval_duration"))
                    reply.write_seconds = _seconds(chunk.get("eval_duration"))
            for choice in chunk.get("choices") or []:  # OpenAI
                piece = choice.get("delta") or choice.get("message") or {}
                parts.append(piece.get("content") or "")
                reply.finish_reason = choice.get("finish_reason") or reply.finish_reason
            usage = chunk.get("usage")
            if isinstance(usage, dict):
                reply.prompt_tokens = usage.get("prompt_tokens")
                reply.completion_tokens = usage.get("completion_tokens")
    except (AttributeError, TypeError) as error:
        raise LLMError(f"unexpected completion shape: {error}") from error
    reply.content = "".join(parts)
    if not reply.content:
        # "length" here: the allowance was spent before any text (a hosted
        # model's thinking counts against it), not a model that said nothing.
        raise LLMError(f"the completion has no text content{_ending(reply)}")
    return reply


def _ending(reply: Reply) -> str:
    """Why the server stopped writing, for an error message: "stop" is a
    finished reply, "length" one cut off by its token allowance."""
    return f" (finish reason: {reply.finish_reason or 'not given'})"


@dataclass
class LLMClient:
    config: LLMConfig = field(default_factory=LLMConfig.from_env)
    transport: Transport | None = None
    log_dir: Path | None = None
    cache_dir: Path | None = None
    calls: int = 0
    exchanges: list[dict[str, Any]] = field(default_factory=list)

    pending: tuple[dict[str, Any], bytes] | None = None
    warnings: list[str] = field(default_factory=list)
    # The availability check; a short timeout, so a dead endpoint costs seconds.
    probe: Transport | None = None
    problem: str | None = None  # why ``available()`` last said no
    # Set by a run: once set, the next call or streamed line raises RunCancelled.
    cancel: threading.Event | None = None

    def __post_init__(self) -> None:
        if self.transport is None:
            self.transport = urllib_transport(
                self.config.timeout, self.config.first_token_timeout, self.stopped
            )
            if self.probe is None:
                self.probe = urllib_transport(PROBE_TIMEOUT, PROBE_TIMEOUT)

    def stopped(self) -> bool:
        return self.cancel is not None and self.cancel.is_set()

    def _send(
        self, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        assert self.transport is not None
        return self.transport(url, headers, body)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def available(self) -> bool:
        """The endpoint answers within ``PROBE_TIMEOUT`` seconds and, for
        Ollama, lists the configured model; ``problem`` says why not. Other
        OpenAI-compatible servers list ids in their own form (Gemini's
        "models/<name>", a llama.cpp file path, Azure's base models), so a
        model missing from their list is only noted in ``problem``."""
        root = re.sub(r"/v1$", "", self.config.base_url.rstrip("/"))
        ollama = self.config.endpoint_api == "ollama"
        url = f"{root}/v1/models" if ollama else f"{self.config.base_url}/models"
        probe = self.probe or self.transport
        assert probe is not None
        try:
            status, raw = probe(url, self._headers(), None)
        except LLMUnavailable as error:
            self.problem = f"no model endpoint at {self.config.base_url} ({error})"
            return False
        if status != 200:
            self.problem = f"{url} answered HTTP {status}"
            return False
        listed = listed_models(raw)
        self.problem = None
        if listed is not None and not model_listed(self.config.model, listed):
            self.problem = (
                f"model {self.config.model} is not listed at {self.config.base_url} "
                f"(listed: {', '.join(listed[:10]) or 'none'})"
            )
            return not ollama
        return True

    def _payload(
        self,
        system: str,
        user: str,
        max_tokens: int,
        schema: dict[str, Any] | None,
    ) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        if self.config.endpoint_api == "ollama":
            return {
                "model": self.config.model,
                "messages": messages,
                "stream": True,
                "format": schema or "json",
                "options": {
                    "temperature": self.config.temperature,
                    "num_predict": max_tokens,
                    "num_ctx": self.config.num_ctx,
                },
                "keep_alive": self.config.keep_alive,
            }
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.config.reasoning_effort:
            payload["reasoning_effort"] = self.config.reasoning_effort
        return payload

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 6000,
        schema: dict[str, Any] | None = None,
        store: bool = True,
    ) -> dict[str, Any]:
        """One chat completion that must come back as a JSON object. ``schema``
        is the reply's JSON schema, enforced by Ollama; a server that refuses
        it is asked again in plain JSON mode. With ``store=False`` the reply is
        cached only when the caller ``accept``s it, so a reply that yields no
        draft is not replayed by every re-run."""
        payload = self._payload(system, user, max_tokens, schema)
        status, raw, seconds, cached = self._exchange(payload)
        refused = _refused_schema(status, raw)
        if refused and schema is not None and "format" in payload:
            # A schema the server cannot turn into a grammar: plain JSON mode.
            payload = {**payload, "format": "json"}
            status, raw, seconds, cached = self._exchange(payload)
        if status >= 500:
            raise LLMUnavailable(f"HTTP {status} from the model endpoint")
        if status != 200:
            raise LLMError(f"HTTP {status} from the model endpoint: {raw[:300]!r}")
        reply = parse_reply(raw)
        try:
            data = extract_json_object(reply.content)
        except LLMError as error:
            # Invalid JSON with "stop" is the model's format; with "length"
            # the reply was cut off by its allowance.
            raise LLMError(f"{error}{_ending(reply)}") from error
        self.pending = None
        if not cached:
            if store:
                self._store(payload, raw)
            else:
                self.pending = (payload, raw)
        exchange = self._record(reply, seconds, cached)
        prompt = reply.prompt_tokens or 0
        if (
            self.config.endpoint_api == "ollama"
            and prompt
            and prompt + max_tokens > self.config.num_ctx
        ):
            self.warnings.append(
                f"model call {self.calls}: a prompt of {prompt} tokens plus up to "
                f"{max_tokens} reply tokens exceeds the context of "
                f"{self.config.num_ctx}; raise WHOAMI_LLM_NUM_CTX"
            )
        data.setdefault("_meta", {})
        if isinstance(data["_meta"], dict):
            data["_meta"].update(exchange)
        return data

    def _exchange(self, payload: dict[str, Any]) -> tuple[int, bytes, float, bool]:
        """Send one request (or read its cached reply) and log both sides."""
        if self.stopped():
            raise RunCancelled(CANCELLED)
        body = json.dumps(payload).encode("utf-8")
        self.calls += 1
        self._log(f"{self.calls:03d}-request.json", body)
        started = time.perf_counter()
        cached = self._cached(body)
        if cached is not None:
            status, raw = 200, cached
        else:
            status, raw = self._send(self.config.chat_url, self._headers(), body)
        self._log(f"{self.calls:03d}-response.json", raw)
        return status, raw, time.perf_counter() - started, cached is not None

    def _record(self, reply: Reply, seconds: float, cached: bool) -> dict[str, Any]:
        exchange: dict[str, Any] = {
            "call": self.calls,
            "elapsed_seconds": round(seconds, 3),
            "prompt_tokens": reply.prompt_tokens,
            "completion_tokens": reply.completion_tokens,
            "finish_reason": reply.finish_reason,
            "cached": cached,
            "load_seconds": reply.load_seconds,
            "prompt_seconds": reply.prompt_seconds,
            "write_seconds": reply.write_seconds,
        }
        # Writing speed: Ollama's writing time when it gives one, else the
        # whole call (which includes loading the model and reading the prompt).
        spent = reply.write_seconds or seconds
        if reply.completion_tokens and spent > 0 and not cached:
            exchange["tokens_per_second"] = round(reply.completion_tokens / spent, 2)
        self.exchanges.append(exchange)
        return exchange

    def accept(self) -> None:
        """Cache the last reply that was asked for with ``store=False``."""
        if self.pending is not None:
            self._store(*self.pending)
            self.pending = None

    def context_warnings(self) -> list[str]:
        """Calls whose prompt filled most of Ollama's context window or left
        too little room for the reply: the server drops the start of a prompt
        that does not fit."""
        if self.config.endpoint_api != "ollama":
            return []
        limit = self.config.num_ctx * CONTEXT_WARNING
        return [
            f"model call {exchange['call']} used {exchange['prompt_tokens']} of "
            f"{self.config.num_ctx} context tokens for its prompt; raise "
            "WHOAMI_LLM_NUM_CTX"
            for exchange in self.exchanges
            if (exchange.get("prompt_tokens") or 0) >= limit
        ] + [w for w in self.warnings]

    def _cache_path(self, body: bytes) -> Path | None:
        if self.cache_dir is None:
            return None
        key = hashlib.sha256(self.config.chat_url.encode("utf-8") + b" " + body)
        return self.cache_dir / f"{key.hexdigest()}.json"

    def _cached(self, body: bytes) -> bytes | None:
        path = self._cache_path(body)
        return path.read_bytes() if path is not None and path.is_file() else None

    def _store(self, payload: dict[str, Any], raw: bytes) -> None:
        path = self._cache_path(json.dumps(payload).encode("utf-8"))
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written whole or not at all: a broken file would answer every re-run.
        handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".part")
        with os.fdopen(handle, "wb") as file:
            file.write(raw)
        os.replace(temporary, path)

    def _log(self, name: str, data: bytes) -> None:
        if self.log_dir is None:
            return
        self.log_dir.mkdir(parents=True, exist_ok=True)
        (self.log_dir / name).write_bytes(data)
