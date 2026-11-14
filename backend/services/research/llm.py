"""A small OpenAI-compatible chat client. Ollama's ``/v1`` endpoint is the default;
any OpenAI-compatible server works with ``WHOAMI_LLM_BASE_URL`` and an API key.

Every exchange is written to the run folder so a run can be audited and the
model step replayed from the recorded response."""

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

Transport = Callable[[str, dict[str, str], bytes | None], tuple[int, bytes]]
"""(url, headers, body or None for GET) -> (status, body)."""


class LLMError(RuntimeError):
    """The endpoint answered, but not with something usable."""


class LLMUnavailable(LLMError):
    """No endpoint, a connection failure or a server error: fall back to templates."""


@dataclass(frozen=True)
class LLMConfig:
    base_url: str = "http://127.0.0.1:11434/v1"
    model: str = "llama3.1:8b"
    api_key: str | None = None
    timeout: float = 300.0
    temperature: float = 0.1

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls(
            base_url=os.environ.get("WHOAMI_LLM_BASE_URL", cls.base_url).rstrip("/"),
            model=os.environ.get("WHOAMI_LLM_MODEL", cls.model),
            api_key=os.environ.get("WHOAMI_LLM_API_KEY") or None,
            timeout=float(os.environ.get("WHOAMI_LLM_TIMEOUT", cls.timeout)),
        )


def urllib_transport(timeout: float) -> Transport:
    def send(
        url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        request = Request(
            url, data=body, headers=headers, method="POST" if body else "GET"
        )
        try:
            response = urlopen(request, timeout=timeout)
        except HTTPError as error:
            response = error
        except (URLError, OSError, HTTPException) as error:
            raise LLMUnavailable(f"{url}: {error}") from error
        with response:
            return response.status, response.read()

    return send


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


class LLMClient:
    def __init__(
        self,
        config: LLMConfig | None = None,
        transport: Transport | None = None,
        log_dir: Path | None = None,
    ) -> None:
        self.config = config or LLMConfig.from_env()
        self.transport = transport or urllib_transport(self.config.timeout)
        self.log_dir = log_dir
        self.calls = 0

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def available(self) -> bool:
        try:
            status, _ = self.transport(
                f"{self.config.base_url}/models", self._headers(), None
            )
        except LLMUnavailable:
            return False
        return status == 200

    def complete_json(
        self, system: str, user: str, *, max_tokens: int = 6000
    ) -> dict[str, Any]:
        """One chat completion that must come back as a JSON object."""
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.config.temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        body = json.dumps(payload).encode("utf-8")
        self.calls += 1
        self._log(f"{self.calls:03d}-request.json", body)
        started = time.perf_counter()
        status, raw = self.transport(
            f"{self.config.base_url}/chat/completions", self._headers(), body
        )
        self._log(f"{self.calls:03d}-response.json", raw)
        elapsed = time.perf_counter() - started
        if status >= 500:
            raise LLMUnavailable(f"HTTP {status} from the model endpoint")
        if status != 200:
            raise LLMError(f"HTTP {status} from the model endpoint: {raw[:300]!r}")
        try:
            reply = json.loads(raw)
            content = reply["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMError(f"unexpected completion shape: {error}") from error
        if not isinstance(content, str):
            raise LLMError("the completion has no text content")
        data = extract_json_object(content)
        data.setdefault("_meta", {})
        if isinstance(data["_meta"], dict):
            data["_meta"]["elapsed_seconds"] = round(elapsed, 3)
        return data

    def _log(self, name: str, data: bytes) -> None:
        if self.log_dir is None:
            return
        self.log_dir.mkdir(parents=True, exist_ok=True)
        (self.log_dir / name).write_bytes(data)
