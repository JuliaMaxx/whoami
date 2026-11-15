"""Read an upload once through the parser registry, then observe one marker at a
time without guessing.

Every provider has a profile that documents its build and strand assumptions.
Neither is trusted: ``observe`` confirms the genome build by comparing the file's
position with the marker's placements, and a declared build that disagrees with
the position withholds the call.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from backend.models import ParseResult
from backend.models.api import MarkerStatus
from backend.models.trait import GenomeBuild, Marker, normalize_genotype
from backend.services.dna_format_detector import detect_format
from backend.services.parsers import (
    parse_23andme,
    parse_ancestry,
    parse_ftdna,
    parse_gedmatch,
    parse_livingdna,
    parse_myheritage,
    parse_vcf,
)

AUTOSOMES = {str(number) for number in range(1, 23)}
Orientation = Literal["forward", "reverse", "unknown"]
MAX_DIAGNOSTICS = 20
NO_CALL_CHARS = set("-0.?")
# Parser messages about the call text itself are not reported: the raw call is
# kept and classified per marker (no_call, partial, unsupported) when it matters.
STRUCTURAL_PROBLEMS = ("invalid format", "invalid chromosome", "invalid position")
UNSUPPORTED_FORMAT = (
    "Unsupported DNA format; expected a 23andMe, AncestryDNA, MyHeritage, "
    "FamilyTreeDNA, Living DNA or GEDmatch export, or a single-sample VCF file."
)


@dataclass(frozen=True)
class ProviderProfile:
    """What a provider documents about its files. Confirmed per marker, not trusted."""

    key: str
    label: str
    parser: Callable[[list[str]], ParseResult]
    default_build: GenomeBuild | None  # the documented reference assembly
    orientation: Orientation  # the documented strand of the reported alleles
    notes: str


PROFILES: dict[str, ProviderProfile] = {
    profile.key: profile
    for profile in (
        ProviderProfile(
            "23andme",
            "23andMe",
            parse_23andme,
            "GRCh37",
            "forward",
            "The header states the build ('build 37') and the strand ('plus "
            "strand'); '--' is a no-call; D/I mark indels.",
        ),
        ProviderProfile(
            "ancestry",
            "AncestryDNA",
            parse_ancestry,
            "GRCh37",
            "forward",
            "The header states 'build 37'; alleles come in two columns and '0' "
            "marks a missing allele.",
        ),
        ProviderProfile(
            "myheritage",
            "MyHeritage",
            parse_myheritage,
            "GRCh37",
            "forward",
            "Quoted CSV; MyHeritage documents build 37 and forward-strand "
            "calls; '--' is a no-call.",
        ),
        ProviderProfile(
            "ftdna",
            "FamilyTreeDNA",
            parse_ftdna,
            "GRCh37",
            "forward",
            "CSV with RSID, Chromosome, Position, Result; build 37 for current "
            "exports; '--' is a no-call.",
        ),
        ProviderProfile(
            "livingdna",
            "Living DNA",
            parse_livingdna,
            "GRCh37",
            "forward",
            "The header states 'build 37'; '--' is a no-call.",
        ),
        ProviderProfile(
            "gedmatch",
            "GEDmatch",
            parse_gedmatch,
            "GRCh37",
            "forward",
            "Converted from a vendor export; build 37 is assumed and confirmed "
            "by position; an empty genotype field is a no-call.",
        ),
        ProviderProfile(
            "vcf",
            "VCF",
            parse_vcf,
            None,
            "forward",
            "Build from the ##reference header when present, otherwise by "
            "position only; REF and ALT are forward-strand by definition; one "
            "sample; SNVs only; './.' is an explicit no-call and a site absent "
            "from the file is missing, not reference.",
        ),
    )
}


@dataclass(frozen=True)
class Row:
    rsid: str
    chromosome: str
    position: int
    genotype: str | None  # the raw text of the call, never cleaned
    reference: str | None = None  # the file's REF base, when the format has one


@dataclass(frozen=True)
class Upload:
    provider: str
    provider_label: str
    genome_build: GenomeBuild | None  # declared by the file, confirmed per marker
    orientation: Orientation | None
    rows: dict[str, list[Row]] = field(default_factory=dict)
    invalid_rsids: frozenset[str] = frozenset()
    diagnostics: list[str] = field(default_factory=list)
    rows_read: int = 0
    lines_skipped: int = 0


@dataclass(frozen=True)
class MarkerObservation:
    status: MarkerStatus
    note: str
    genotype: str | None = None  # normalized when found
    genome_build: GenomeBuild | None = None  # confirmed by position when found


def decode_upload(data: bytes) -> list[str]:
    """Strict UTF-8: dropping invalid bytes could turn a malformed call into AA."""
    return data.decode("utf-8-sig").split("\n")


def _header_value(values: set[str], name: str, diagnostics: list[str]) -> str | None:
    if len(values) != 1:
        if values:
            diagnostics.append(f"Conflicting {name} header lines.")
        return None
    return next(iter(values))


def declared_build(header: str, diagnostics: list[str]) -> GenomeBuild | None:
    """'build 37', 'GRCh38', 'hg19', 'b37', 'hs37d5', 'human_g1k_v37'.

    The real 23andMe preamble also says "reference human assembly builds:",
    which must not be read as a build."""
    found = set(
        re.findall(
            r"(?:\bbuild\s*|\bgrch|\bhg|\bhs|\bb|_v|assembly)(19|18|36|37|38)(?!\d)",
            header.lower(),
        )
    )
    declared = _header_value(
        {{"19": "37", "18": "36"}.get(value, value) for value in found},
        "genome build",
        diagnostics,
    )
    if declared == "37":
        return "GRCh37"
    if declared == "38":
        return "GRCh38"
    if declared is not None:
        diagnostics.append(f"Unrecognized genome build header: {declared}.")
    return None


def declared_strand(header: str, diagnostics: list[str]) -> Orientation | None:
    strands: set[str] = set()
    for line in header.split("\n"):
        if "strand" in line:
            strands.update(
                re.findall(
                    r"\b(plus|minus|forward|reverse|unknown)(?:\s+\([+-]\))?\s+strand\b",
                    line,
                )
                or ["unknown"]
            )
    orientations = {
        {"plus": "forward", "minus": "reverse"}.get(value, value) for value in strands
    }
    declared = _header_value(orientations, "strand", diagnostics)
    known: dict[str, Orientation] = {"forward": "forward", "reverse": "reverse"}
    if declared is None:
        return None
    return known.get(declared, "unknown")


def _columns(line: str) -> list[str]:
    """Non-empty columns, tab-separated or (tolerated) whitespace-separated."""
    text = line.strip()
    if "\t" in text:
        parts = [part.strip() for part in text.split("\t")]
    else:
        parts = text.split()
    return [part for part in parts if part]


def _vcf_samples(lines: list[str]) -> int:
    """Sample columns, from ``#CHROM`` and from the widest data row."""
    samples = 0
    for line in lines:
        if line.startswith("##") or not line.strip():
            continue
        samples = max(samples, len(_columns(line)) - 9)
    return samples


def _row_ids(line: str, key: str) -> list[str]:
    """The rsIDs a data row names: VCF's ID column, else the first field."""
    text = line.strip()
    if key == "vcf":
        columns = _columns(text)
        if len(columns) < 3:
            return [columns[0].lower()] if columns else []
        return [rsid.lower() for rsid in columns[2].split(";") if rsid]
    token = re.split(r"[,\t\s]+", text.strip('"'))[0].strip('"').lower()
    return [token] if token else []


def read_upload(lines: list[str]) -> Upload:
    """Detect the provider, parse through its profile, keep raw calls per rsID."""
    lines = [line.lstrip("﻿") for line in lines]
    try:
        key = detect_format(lines)
    except ValueError as error:
        raise ValueError(UNSUPPORTED_FORMAT) from error
    profile = PROFILES.get(key)
    if profile is None:
        raise ValueError(UNSUPPORTED_FORMAT)
    if key == "vcf" and _vcf_samples(lines) > 1:
        raise ValueError(
            "Unsupported VCF layout; multi-sample files are not read. Export the "
            "one sample you want to analyze."
        )
    diagnostics: list[str] = []
    comments = [line.strip() for line in lines if line.strip().startswith("#")]
    header = "\n".join(comments).lower()
    genome_build = declared_build(header, diagnostics)
    orientation = declared_strand(header, diagnostics) or profile.orientation

    parsed = profile.parser(lines)
    structural = [
        problem for problem in parsed.errors if problem.endswith(STRUCTURAL_PROBLEMS)
    ]
    invalid: set[str] = set()
    for problem in structural:
        number = re.match(r"Line (\d+):", problem)
        if number is None:
            continue
        line = (
            lines[int(number.group(1)) - 1]
            if int(number.group(1)) <= len(lines)
            else ""
        )
        invalid.update(_row_ids(line, key))
    diagnostics.extend(structural)
    if len(diagnostics) > MAX_DIAGNOSTICS:
        hidden = len(diagnostics) - MAX_DIAGNOSTICS
        diagnostics = diagnostics[:MAX_DIAGNOSTICS]
        diagnostics.append(f"... and {hidden} more lines with problems.")
    # A malformed duplicate must not disappear and leave a clean call usable.
    parsed_counts = Counter(variant.rsid.lower() for variant in parsed.variants)
    source_counts: Counter[str] = Counter()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for token in _row_ids(stripped, key):
            if token.startswith("rs") and token != "rsid":
                source_counts[token] += 1
    invalid.update(
        rsid for rsid, count in source_counts.items() if parsed_counts[rsid] != count
    )
    rows: dict[str, list[Row]] = {}
    for variant in parsed.variants:
        raw = variant.raw_genotype
        if raw is None and variant.genotype is not None:
            raw = "".join(variant.genotype)  # parser without raw calls yet
        row = Row(
            variant.rsid.lower(),
            variant.chromosome,
            variant.position,
            raw,
            variant.reference_allele,
        )
        rows.setdefault(row.rsid, []).append(row)
    return Upload(
        provider=profile.key,
        provider_label=profile.label,
        genome_build=genome_build,
        orientation=orientation,
        rows=rows,
        invalid_rsids=frozenset(invalid),
        diagnostics=diagnostics,
        rows_read=len(parsed.variants),
        lines_skipped=len(structural),
    )


def call_status(genotype: str | None) -> MarkerStatus:
    """Classify one raw call; only a clean two-letter SNV call is usable."""
    if not genotype or set(genotype) <= NO_CALL_CHARS:
        return "no_call"
    if set(genotype) & NO_CALL_CHARS and re.fullmatch(r"[ACGT?\-0.]+", genotype):
        return "partial"
    if not re.fullmatch(r"[ACGTID]+", genotype):
        return "unsupported"
    if len(genotype) != 2 or any(c in genotype for c in "ID"):
        return "unsupported"
    return "found"


def observe(upload: Upload, marker: Marker) -> MarkerObservation:
    """One status per marker; every check that fails withholds the genotype."""
    if marker.rsid in upload.invalid_rsids:
        return MarkerObservation(
            "unsupported", "A row for this marker has an unreadable layout."
        )
    rows = upload.rows.get(marker.rsid, [])
    if not rows:
        return MarkerObservation("missing", "This marker is not in the uploaded file.")
    calls = []
    for row in rows:
        genotype = row.genotype.upper() if row.genotype else None
        status = call_status(genotype)
        if status == "found" and genotype is not None:
            genotype = normalize_genotype(genotype)
        calls.append((row.chromosome, row.position, genotype, status))
    if len(set(calls)) > 1:
        return MarkerObservation(
            "conflicting",
            "The file lists this marker more than once with different calls.",
        )
    chromosome, position, genotype, status = calls[0]
    if status != "found" or genotype is None:
        notes = {
            "no_call": "The file has no genotype call for this marker.",
            "partial": "The file has an incomplete call for this marker.",
            "unsupported": "The call is not a diploid two-letter SNV genotype.",
        }
        return MarkerObservation(status, notes[status])
    if upload.orientation == "reverse":
        return MarkerObservation(
            "unsupported",
            "Reverse-strand files are not supported; alleles would need conversion.",
        )
    if chromosome not in AUTOSOMES:
        return MarkerObservation("unsupported", "Only autosomal markers are supported.")
    matched = [
        placement.genome_build
        for placement in marker.placements
        if placement.chromosome == chromosome and placement.position == position
    ]
    if not matched:
        return MarkerObservation(
            "build_mismatch",
            f"Position chr{chromosome}:{position} does not match this marker on "
            + " or ".join(p.genome_build for p in marker.placements)
            + ".",
        )
    if upload.genome_build is not None and upload.genome_build not in matched:
        return MarkerObservation(
            "build_mismatch",
            f"The file declares {upload.genome_build} but this position belongs to "
            f"{matched[0]}.",
        )
    reference = rows[0].reference
    if reference is not None and reference not in marker.alleles:
        return MarkerObservation(
            "unsupported",
            f"The file's reference allele {reference} at this position is not one "
            f"of the studied {'/'.join(marker.alleles)} alleles; the file may use "
            "another reference or strand.",
        )
    if not set(genotype) <= set(marker.alleles):
        return MarkerObservation(
            "unsupported",
            f"The call {genotype} contains an allele outside the studied "
            f"{'/'.join(marker.alleles)} pair.",
        )
    return MarkerObservation(
        "found",
        f"Found {genotype} at chr{chromosome}:{position} ({matched[0]}).",
        genotype=genotype,
        genome_build=matched[0],
    )
