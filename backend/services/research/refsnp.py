"""Marker resolution against NCBI RefSNP.

Contract used by ``run.py``::

    resolve(rsid, *, cache_dir, fetch) -> ResolvedMarker

- Reads ``https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/<number>`` through
  ``fetch`` and caches the raw bytes at ``cache_dir/<rsid>.json``; a cached
  file is used without a network call.
- ``alleles`` lists the reference allele first, then the alternates ordered by
  frequency when RefSNP reports one, else in RefSNP order.
- Placements: GRCh37 and GRCh38 from ``placements_with_allele``; the 1-based
  position is ``spdi.position + 1``.
- A merged rsID (no ``primary_snapshot_data``) is followed once to the record
  it was merged into; the result keeps the requested rsID and says so in a
  warning.
- Raises ``ResolveError`` (a ``ValueError``) when the response is unusable."""

import json
import re
from pathlib import Path
from typing import Any, NamedTuple, cast

from backend.models.trait import Allele, GenomeBuild, Placement

from .types import Fetch, ResolvedMarker

REFSNP_URL = "https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/{number}"
RECORD_URL = "https://www.ncbi.nlm.nih.gov/snp/rs{number}"
BUILDS: tuple[GenomeBuild, ...] = ("GRCh37", "GRCh38")
NUCLEOTIDES = ("A", "C", "G", "T")
RSID = re.compile(r"^rs\d+$")
CHROMOSOME_SEQ_ID = re.compile(r"^NC_(\d{6})\.\d+$")  # NC_000012.12: chromosome 12
AUTOSOMES = {str(number) for number in range(1, 23)}
OTHER_CHROMOSOMES = {23: "X", 24: "Y", 12920: "MT"}
USABLE_KEYS = ("primary_snapshot_data", "merged_snapshot_data", "merged_into")


class ResolveError(ValueError):
    """RefSNP did not return a usable record for this rsID."""


class RefSnpUnavailable(ResolveError):
    """RefSNP was busy or down (HTTP 429 or 5xx): try again later."""


class Site(NamedTuple):
    """One chromosome placement and the SPDI alleles RefSNP lists on it."""

    placement: Placement
    spdis: list[dict[str, Any]]


def resolve(rsid: str, *, cache_dir: Path, fetch: Fetch) -> ResolvedMarker:
    rsid = rsid.strip().lower()
    if not RSID.match(rsid):
        raise ResolveError(f"{rsid!r} is not an rsID")
    warnings: list[str] = []
    record = _record(rsid, cache_dir, fetch)
    current = rsid
    if "primary_snapshot_data" not in record:
        current = _merged_into(rsid, record)
        warnings.append(f"{rsid} merged into {current}")
        record = _record(current, cache_dir, fetch)
        if "primary_snapshot_data" not in record:
            raise ResolveError(
                f"{rsid}: merged into {current}, which has no placements either"
            )
    try:
        return _marker(rsid, current, record["primary_snapshot_data"], warnings)
    except ResolveError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ResolveError(f"{rsid}: unexpected RefSNP record ({error})") from error


def _record(rsid: str, cache_dir: Path, fetch: Fetch) -> dict[str, Any]:
    """The parsed record, from the cache when present, else fetched and cached."""
    path = cache_dir / f"{rsid}.json"
    if path.is_file():
        return _parse(rsid, path.read_bytes(), f"cached {path}")
    url = REFSNP_URL.format(number=rsid[2:])
    status, body = fetch(url)
    if status == 429 or status >= 500:
        raise RefSnpUnavailable(f"{rsid}: RefSNP answered HTTP {status} for {url}")
    if status != 200:
        raise ResolveError(f"{rsid}: RefSNP answered HTTP {status} for {url}")
    record = _parse(rsid, body, url)
    if not any(key in record for key in USABLE_KEYS):
        # A 200 can still carry an error record; caching it would hide the
        # marker until someone deletes the file.
        detail = record.get("error") or record.get("message") or "no snapshot data"
        raise ResolveError(f"{rsid}: RefSNP returned an unusable record ({detail})")
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return record


def _parse(rsid: str, body: bytes, origin: str) -> dict[str, Any]:
    try:
        record = json.loads(body)
    except ValueError as error:
        raise ResolveError(f"{rsid}: {origin} is not JSON ({error})") from error
    if not isinstance(record, dict):
        raise ResolveError(f"{rsid}: {origin} is not a JSON object")
    return record


def _merged_into(rsid: str, record: dict[str, Any]) -> str:
    """The rsID a retired record was merged into."""
    merged = record.get("merged_snapshot_data") or {}
    targets = merged.get("merged_into") or record.get("merged_into") or []
    if isinstance(targets, (str, int)):
        targets = [targets]
    for target in targets:
        number = str(target).lower().removeprefix("rs")
        if number.isdigit():
            return f"rs{number}"
    raise ResolveError(
        f"{rsid}: the RefSNP record has neither placements nor a merge target"
    )


def _marker(
    rsid: str, current: str, snapshot: dict[str, Any], warnings: list[str]
) -> ResolvedMarker:
    sites = _sites(rsid, snapshot)
    if not sites:
        raise ResolveError(
            f"{rsid}: no GRCh37 or GRCh38 chromosome placement with a "
            "single-nucleotide allele in the RefSNP record"
        )
    for build in BUILDS:
        if build not in sites:
            warnings.append(f"{rsid}: no {build} placement in the RefSNP record")
    if len(sites) == len(BUILDS):
        by_build = {build: _snv_alleles(sites[build].spdis) for build in BUILDS}
        if len(set(by_build.values())) > 1:
            listed = ", ".join(
                f"{build} {'/'.join(sorted(letters))}"
                for build, letters in by_build.items()
            )
            warnings.append(
                f"{rsid}: the single-nucleotide alleles differ between builds "
                f"({listed}); the GRCh38 alleles are used, check the GRCh37 "
                "orientation by hand"
            )
    primary = sites.get("GRCh38") or sites["GRCh37"]
    reference, alternates = _alleles(rsid, primary.spdis, snapshot, warnings)
    return ResolvedMarker(
        rsid=rsid,
        gene=_gene(snapshot),
        reference_allele=reference,
        alleles=[reference, *alternates],
        placements=[sites[build].placement for build in BUILDS if build in sites],
        url=RECORD_URL.format(number=current[2:]),
        warnings=warnings,
    )


def _sites(rsid: str, snapshot: dict[str, Any]) -> dict[GenomeBuild, Site]:
    """The GRCh37/GRCh38 chromosome placements; X, Y and MT are refused."""
    sites: dict[GenomeBuild, Site] = {}
    for placement in snapshot.get("placements_with_allele") or []:
        build = _build(placement)
        chromosome = _chromosome(str(placement.get("seq_id") or ""))
        if build is None or chromosome is None or build in sites:
            continue
        if chromosome not in AUTOSOMES:
            raise ResolveError(
                f"{rsid} is on chromosome {chromosome}; the entry schema only "
                "places autosomal markers"
            )
        spdis = [allele["allele"]["spdi"] for allele in placement.get("alleles") or []]
        snvs = [spdi for spdi in spdis if _is_snv(spdi)]
        if not snvs:
            continue
        position = int(snvs[0]["position"]) + 1
        site = Placement(genome_build=build, chromosome=chromosome, position=position)
        sites[build] = Site(site, spdis)
    return sites


def _build(placement: dict[str, Any]) -> GenomeBuild | None:
    annot = placement.get("placement_annot") or {}
    for trait in annot.get("seq_id_traits_by_assembly") or []:
        name = str(trait.get("assembly_name") or "")
        for build in BUILDS:
            if name.startswith(build):
                return build
    return None


def _chromosome(seq_id: str) -> str | None:
    """``NC_000012.12`` -> ``12``; X, Y and MT by name; None for other sequences."""
    match = CHROMOSOME_SEQ_ID.match(seq_id)
    if match is None:
        return None
    number = int(match.group(1))
    return OTHER_CHROMOSOMES.get(number, str(number))


def _snv_alleles(spdis: list[dict[str, Any]]) -> frozenset[str]:
    """Every base of the single-nucleotide changes at one placement."""
    return frozenset(
        str(spdi[key])
        for spdi in spdis
        if _is_snv(spdi)
        for key in ("deleted_sequence", "inserted_sequence")
    )


def _is_snv(spdi: dict[str, Any]) -> bool:
    return (
        spdi.get("deleted_sequence") in NUCLEOTIDES
        and spdi.get("inserted_sequence") in NUCLEOTIDES
    )


def _alleles(
    rsid: str,
    spdis: list[dict[str, Any]],
    snapshot: dict[str, Any],
    warnings: list[str],
) -> tuple[Allele, list[Allele]]:
    """The reference base and the single-nucleotide alternates by pooled frequency."""
    snvs = [spdi for spdi in spdis if _is_snv(spdi)]
    reference = str(snvs[0]["deleted_sequence"])
    alternates = list(
        dict.fromkeys(
            str(spdi["inserted_sequence"])
            for spdi in snvs
            if spdi["inserted_sequence"] != reference
        )
    )
    skipped = [
        f"{spdi.get('deleted_sequence') or '-'}>{spdi.get('inserted_sequence') or '-'}"
        for spdi in spdis
        if not _is_snv(spdi)
    ]
    if skipped:
        warnings.append(f"{rsid}: ignored non-SNV allele(s) {', '.join(skipped)}")
    if not alternates:
        raise ResolveError(f"{rsid}: no single-nucleotide alternate allele")
    counts = _pooled_counts(snapshot)
    alternates.sort(key=lambda base: (base not in counts, -counts.get(base, 0)))
    if len(alternates) > 1:
        warnings.append(
            f"{rsid} is multi-allelic; alleles ordered "
            f"{reference}/{'/'.join(alternates)} (reference, then alternates by "
            "pooled frequency, unknown last)"
        )
    return cast(Allele, reference), [cast(Allele, base) for base in alternates]


def _pooled_counts(snapshot: dict[str, Any]) -> dict[str, int]:
    """Allele counts summed over every study RefSNP reports, per inserted base."""
    counts: dict[str, int] = {}
    for annotation in snapshot.get("allele_annotations") or []:
        for entry in annotation.get("frequency") or []:
            observation = entry.get("observation") or {}
            count = entry.get("allele_count")
            if _is_snv(observation) and isinstance(count, int):
                base = str(observation["inserted_sequence"])
                counts[base] = counts.get(base, 0) + count
    return counts


def _gene(snapshot: dict[str, Any]) -> str | None:
    for annotation in snapshot.get("allele_annotations") or []:
        for assembly in annotation.get("assembly_annotation") or []:
            for gene in assembly.get("genes") or []:
                if gene.get("locus"):
                    return str(gene["locus"])
    return None
