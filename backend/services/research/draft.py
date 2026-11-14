"""Model drafter (Stage 2 drafting subagent).

Contract used by ``run.py``::

    prompt_version(prompts_dir) -> str
    draft_entry(seed, resolved, alleles, sources, findings, documents, *, llm,
                prompts_dir, provenance) -> TraitEntry

- Prompts live under ``curation/prompts/`` (system and user templates plus the
  JSON schema of ``DraftContent``); ``prompt_version`` is a short hash of them.
- The model answers with a ``DraftContent`` JSON object; it is validated and
  assembled with ``assemble.assemble_entry``. On a validation error the model is
  asked once more with the error text; a second failure raises ``DraftError``
  and ``run.py`` falls back to the template drafter.
- The model never sees or writes markers, placements, alleles, sources or
  findings; it only cites finding ids."""

import hashlib
from pathlib import Path

from backend.models.trait import Allele, Finding, Provenance, Source, TraitEntry

from .llm import LLMClient
from .types import Document, ResolvedMarker, Seed


class DraftError(RuntimeError):
    """The model could not produce a valid draft."""


def prompt_version(prompts_dir: Path) -> str:
    """A short content hash of every prompt file, so drafts record what asked."""
    digest = hashlib.sha256()
    for path in sorted(prompts_dir.glob("*")) if prompts_dir.is_dir() else []:
        if path.is_file():
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def draft_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    documents: list[Document],
    *,
    llm: LLMClient,
    prompts_dir: Path,
    provenance: Provenance,
) -> TraitEntry:
    raise NotImplementedError("Stage 2 model drafter: see the module docstring")
