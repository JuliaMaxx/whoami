"""Read an upload once, then observe one marker at a time without guessing.

Stage 1 accepts identified 23andMe files; Stage 4 routes every format through the
parser registry. ``observe`` already confirms the genome build by comparing the
file's position with the marker's placements instead of trusting the header.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from backend.models.api import MarkerStatus
from backend.models.trait import GenomeBuild, Marker, normalize_genotype
from backend.services.dna_format_detector import detect_format
from backend.services.parsers import parse_23andme
from backend.services.parsers.common import split_line

AUTOSOMES = {str(number) for number in range(1, 23)}
Orientation = Literal["forward", "reverse", "unknown"]
MAX_DIAGNOSTICS = 20
# Parser messages about the call text itself are not reported: the raw call is
# kept and classified per marker (no_call, partial, unsupported) when it matters.
STRUCTURAL_PROBLEMS = ("invalid format", "invalid chromosome", "invalid position")


@dataclass(frozen=True)
class Row:
    rsid: str
    chromosome: str
    position: int
    genotype: str | None  # the raw text of the call, never cleaned


@dataclass(frozen=True)
class Upload:
    provider: str
    genome_build: GenomeBuild | None  # declared by the file, confirmed per marker
    orientation: Orientation | None
    rows: dict[str, list[Row]] = field(default_factory=dict)
    invalid_rsids: frozenset[str] = frozenset()
    diagnostics: list[str] = field(default_factory=list)
    rows_read: int = 0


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


def read_upload(lines: list[str]) -> Upload:
    """Identified 23andMe only; raw calls are kept for strict matching."""
    lines = [line.lstrip("﻿") for line in lines]
    comments = [line.strip() for line in lines if line.strip().startswith("#")]
    header = "\n".join(comments).lower()
    if not re.search(r"\b23andme\b", header) or detect_format(lines) != "23andme":
        raise ValueError(
            "Unsupported DNA format; this version reads identified 23andMe files."
        )
    diagnostics: list[str] = []
    # Only "build 37" / "GRCh37" style mentions count; the real 23andMe preamble
    # also says "reference human assembly builds:", which must not be read as one.
    builds = set(re.findall(r"\b(?:build|grch)\s*(\d+)", header))
    declared = _header_value(builds, "genome build", diagnostics)
    genome_build: GenomeBuild | None = None
    if declared in {"37", "38"}:
        genome_build = "GRCh37" if declared == "37" else "GRCh38"
    elif declared is not None:
        diagnostics.append(f"Unrecognized genome build header: {declared}.")
    strands: set[str] = set()
    for line in comments:
        if "strand" in line.lower():
            strands.update(
                re.findall(
                    r"\b(plus|minus|forward|reverse|unknown)(?:\s+\([+-]\))?\s+strand\b",
                    line.lower(),
                )
                or ["unknown"]
            )
    orientations = {
        {"plus": "forward", "minus": "reverse"}.get(value, value) for value in strands
    }
    declared_strand = _header_value(orientations, "strand", diagnostics)
    known: dict[str, Orientation] = {"forward": "forward", "reverse": "reverse"}
    orientation: Orientation | None = None
    if declared_strand is not None:
        orientation = known.get(declared_strand, "unknown")

    parser_lines = list(lines)
    source_counts: Counter[str] = Counter()
    invalid: set[str] = set()
    for index, line in enumerate(lines):
        if not line.strip() or line.strip().startswith("#"):
            continue
        parts = split_line(line)
        if parts and parts[0].lower() == "rsid":
            continue
        columns = line.rstrip("\r\n").split("\t")
        if len(columns) != 4 or any(
            len(split_line(value)) != 1 for value in columns[:3]
        ):
            diagnostics.append(
                f"Line {index + 1}: unsupported layout; "
                "expected four tab-separated columns"
            )
            if parts:
                invalid.add(parts[0].lower())
            parser_lines[index] = ""
        elif parts:
            source_counts[parts[0].lower()] += 1
    parsed = parse_23andme(parser_lines)
    diagnostics.extend(
        error for error in parsed.errors if error.endswith(STRUCTURAL_PROBLEMS)
    )
    if len(diagnostics) > MAX_DIAGNOSTICS:
        hidden = len(diagnostics) - MAX_DIAGNOSTICS
        diagnostics = diagnostics[:MAX_DIAGNOSTICS]
        diagnostics.append(f"... and {hidden} more lines with problems.")
    parsed_counts = Counter(variant.rsid.lower() for variant in parsed.variants)
    # A malformed duplicate must not disappear and leave a clean call usable.
    invalid.update(
        rsid for rsid, count in source_counts.items() if parsed_counts[rsid] != count
    )
    rows: dict[str, list[Row]] = {}
    for variant in parsed.variants:
        row = Row(
            variant.rsid.lower(),
            variant.chromosome,
            variant.position,
            variant.raw_genotype,
        )
        rows.setdefault(row.rsid, []).append(row)
    return Upload(
        provider="23andme",
        genome_build=genome_build,
        orientation=orientation,
        rows=rows,
        invalid_rsids=frozenset(invalid),
        diagnostics=diagnostics,
        rows_read=len(parsed.variants),
    )


def call_status(genotype: str | None) -> MarkerStatus:
    """Classify one raw call; only a clean two-letter SNV call is usable."""
    if not genotype or set(genotype) <= {"-"}:
        return "no_call"
    if re.fullmatch(r"[ACGT?\-]+", genotype) and any(c in genotype for c in "?-"):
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
