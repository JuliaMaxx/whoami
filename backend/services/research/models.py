"""The models the curator can draft with: ``curation/models.json``.

Contract used by the curator routes::

    load_models(path) -> ModelList
    pick(models, model_id) -> ModelProfile      (the default for None)
    config_for(profile) -> LLMConfig

A profile names a provider (``ollama``, or ``openai`` for any OpenAI-compatible
server such as Google's Gemini API), its address, the model and, for a hosted
model, the name of the environment variable that holds its key. The key itself
is read from the environment when a run starts and is never written to a file,
a run record or an answer of the API."""

import os
from dataclasses import replace
from pathlib import Path
from typing import Literal

from pydantic import Field

from .llm import LLMConfig
from .types import ResearchModel

ROOT = Path(__file__).resolve().parents[3]
MODELS_PATH = ROOT / "curation" / "models.json"


class ModelProfile(ResearchModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")
    label: str
    provider: Literal["ollama", "openai"]
    base_url: str
    model: str
    api_key_env: str | None = None  # the variable's name, never the key
    num_ctx: int = LLMConfig.num_ctx
    # Sent to OpenAI-compatible servers only ("none": Gemini thinks not).
    reasoning_effort: str | None = None
    notes: str = ""


class ModelList(ResearchModel):
    notes: str = ""
    default: str
    models: list[ModelProfile] = Field(min_length=1)


def models_path() -> Path:
    return Path(os.environ.get("WHOAMI_MODELS_PATH") or MODELS_PATH)


def load_models(path: Path | None = None) -> ModelList:
    text = (path or models_path()).read_text(encoding="utf-8")
    models = ModelList.model_validate_json(text)
    ids = [profile.id for profile in models.models]
    if models.default not in ids:
        raise ValueError(f"the default model {models.default!r} is not in the list")
    return models


def pick(models: ModelList, model_id: str | None) -> ModelProfile:
    """The profile with this id, or the default one; ``KeyError`` if unknown."""
    wanted = model_id or models.default
    for profile in models.models:
        if profile.id == wanted:
            return profile
    raise KeyError(wanted)


def missing_key(profile: ModelProfile) -> str | None:
    """The name of the key variable a hosted model needs but does not have."""
    if profile.api_key_env and not os.environ.get(profile.api_key_env):
        return profile.api_key_env
    return None


def config_for(profile: ModelProfile) -> LLMConfig:
    """The client settings of a profile; the timeouts come from the
    environment as for the command line (``WHOAMI_LLM_TIMEOUT``, ...)."""
    key = os.environ.get(profile.api_key_env) if profile.api_key_env else None
    return replace(
        LLMConfig.from_env(),
        base_url=profile.base_url.rstrip("/"),
        model=profile.model,
        api_key=key or None,
        api=profile.provider,
        num_ctx=profile.num_ctx,
        reasoning_effort=profile.reasoning_effort,
    )
