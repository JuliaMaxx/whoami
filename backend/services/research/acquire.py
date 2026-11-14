"""Acquisition from the GWAS Catalog and Europe PMC (Stage 2 acquisition subagent).

Contract used by ``run.py``::

    acquire(seed, *, destination, fetch, limit) -> Acquisition

- Every response is saved byte for byte under ``destination/responses/`` with
  its SHA-256 in a ``SavedResponse``; the run folder is the replay input.
- Seed PMIDs are fetched first (Europe PMC core metadata; full text XML for open
  access papers), then GWAS ontology terms, associations and their studies and
  papers, then a bounded title/abstract search per seed name and synonym.
- Network failures become warnings and empty results, never exceptions."""

from pathlib import Path

from .types import Acquisition, Fetch, Seed

GWAS_BASE = "https://www.ebi.ac.uk/gwas/rest/api/v2"
EPMC_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"


def acquire(
    seed: Seed, *, destination: Path, fetch: Fetch, limit: int = 10
) -> Acquisition:
    raise NotImplementedError("Stage 2 acquisition: see the module docstring")
