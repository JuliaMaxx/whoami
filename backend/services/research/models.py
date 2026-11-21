"""The models the curator can draft with: ``curation/models.json``.

Contract used by the curator routes::

    load_models(path) -> ModelList
    pick(models, model_id) -> ModelProfile      (the default for None)
    config_for(profile) -> LLMConfig

Profiles name locally hosted Ollama models and their endpoint addresses.
No API keys or external model providers are supported."""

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
    provider: Literal["ollama"]
    base_url: str
    model: str
    num_ctx: int = LLMConfig.num_ctx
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


def config_for(profile: ModelProfile) -> LLMConfig:
    """The client settings of a profile; the timeouts come from the
    environment as for the command line (``WHOAMI_LLM_TIMEOUT``, ...)."""
    return replace(
        LLMConfig.from_env(),
        base_url=profile.base_url.rstrip("/"),
        model=profile.model,
        num_ctx=profile.num_ctx,
    )
