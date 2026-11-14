"""Marker resolution against NCBI RefSNP (implemented by the Stage 2 marker subagent).

Contract used by ``run.py``::

    resolve(rsid, *, cache_dir, fetch) -> ResolvedMarker

- Reads ``https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/<number>`` through
  ``fetch`` and caches the raw bytes at ``cache_dir/<rsid>.json``; a cached
  file is used without a network call.
- ``alleles`` lists the reference allele first, then the alternates ordered by
  frequency when RefSNP reports one, else in RefSNP order.
- Placements: GRCh37 and GRCh38 from ``placements_with_allele``; the 1-based
  position is ``spdi.position + 1``.
- Raises ``ResolveError`` (a ``ValueError``) when the response is unusable."""

from pathlib import Path

from .types import Fetch, ResolvedMarker

REFSNP_URL = "https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/{number}"


class ResolveError(ValueError):
    """RefSNP did not return a usable record for this rsID."""


def resolve(rsid: str, *, cache_dir: Path, fetch: Fetch) -> ResolvedMarker:
    raise NotImplementedError("Stage 2 marker resolver: see the module docstring")
