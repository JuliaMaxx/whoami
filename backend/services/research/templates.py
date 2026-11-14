"""Deterministic template drafter, the fallback when no model endpoint answers
(Stage 2 drafting subagent).

Contract used by ``run.py``::

    draft_entry(seed, resolved, alleles, sources, findings, *, provenance)
        -> TraitEntry

Builds a ``DraftContent`` from the findings alone (no invented facts: every
sentence names what the findings report, with "in the included research"), then
``assemble.assemble_entry`` turns it into a validated entry."""

from backend.models.trait import Allele, Finding, Provenance, Source, TraitEntry

from .types import ResolvedMarker, Seed


def draft_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    *,
    provenance: Provenance,
) -> TraitEntry:
    raise NotImplementedError("Stage 2 template drafter: see the module docstring")
