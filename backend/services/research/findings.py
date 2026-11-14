"""Findings and sources from the acquisition (Stage 2 acquisition subagent).

Contract used by ``run.py``::

    structured_findings(seed, acquisition, resolved) -> (sources, findings)
    llm_findings(seed, acquisition, resolved, sources, findings, *, llm,
                 prompts_dir) -> list[Finding]

- Sources: one ``dbsnp_<rsid>`` source per resolved marker and one per
  document (id ``pmid_<pmid>`` or the document id), with reference text built
  from authors, year, journal, DOI and PMID.
- Structured findings come from GWAS association rows (rsID, effect allele,
  reported trait, p-value, sample) with ``locator`` naming the association id;
  a finding for a marker that is not resolved is kept as ``context``.
- Model-assisted findings read abstracts and full text; every finding carries a
  verbatim ``quote`` that must be found in the document text, otherwise it is
  dropped with a warning. Finding ids continue the ``f<n>`` sequence."""

from pathlib import Path

from backend.models.trait import Finding, Source

from .llm import LLMClient
from .types import Acquisition, ResolvedMarker, Seed


def structured_findings(
    seed: Seed, acquisition: Acquisition, resolved: dict[str, ResolvedMarker]
) -> tuple[list[Source], list[Finding]]:
    raise NotImplementedError("Stage 2 findings: see the module docstring")


def llm_findings(
    seed: Seed,
    acquisition: Acquisition,
    resolved: dict[str, ResolvedMarker],
    sources: list[Source],
    findings: list[Finding],
    *,
    llm: LLMClient,
    prompts_dir: Path,
) -> list[Finding]:
    raise NotImplementedError("Stage 2 findings: see the module docstring")
