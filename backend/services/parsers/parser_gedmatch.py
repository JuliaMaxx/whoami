"""GEDmatch export: a ``# GEDmatch ...`` preamble that varies, four columns
``rsid,chromosome,position,genotype`` (sometimes quoted), ``--`` or an empty
genotype field for a no-call."""

from fastapi.logger import logger

from backend.models import ParseResult, Variant
from backend.services.parsers.common import (
    VALID_CHROMOSOMES,
    is_standard_rsid,
    literal_call,
    normalize_chromosome,
    parse_position,
    read_header,
    split_line,
    tolerant_genotype,
)


def parse_gedmatch(lines: list[str]) -> ParseResult:
    """Rows into Variants; ``raw_genotype`` is the literal genotype field.

    The header row (plain or quoted, a data line or a ``#`` comment) names the
    columns, so extra columns are ignored. An empty genotype field is kept as
    the empty call (a no-call, never a structural error). A row with fewer than
    three fields, an unknown chromosome or a bad position is dropped with an
    error."""
    variants: list[Variant] = []
    errors: list[str] = []
    header: dict[str, int] | None = None

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if header is None:
                header = read_header(split_line(line.lstrip("#")))
            continue
        parts = split_line(line)
        if header is None:
            header = read_header(parts)
            if header is not None:
                continue
        if len(parts) < 3:
            errors.append(f"Line {line_number}: invalid format")
            continue
        rsid = parts[0].lstrip("\ufeff")
        chrom = normalize_chromosome(parts[1])
        if chrom not in VALID_CHROMOSOMES:
            errors.append(f"Line {line_number}: invalid chromosome")
            continue
        try:
            position = parse_position(parts[2])
        except ValueError:
            errors.append(f"Line {line_number}: invalid position")
            continue
        if not is_standard_rsid(rsid):
            errors.append(f"Line {line_number}: invalid rsid")
        raw = literal_call(raw_line, header, parts)
        genotype = tolerant_genotype(parts, header, raw)
        if genotype is None:
            errors.append(f"Line {line_number}: invalid genotype")
        variants.append(
            Variant(
                rsid=rsid,
                chromosome=chrom,
                position=position,
                genotype=genotype,
                raw_genotype=raw,
            )
        )

    if errors:
        # One summary line; a real file has thousands of no-call rows.
        logger.warning("GEDmatch parse: %d lines flagged (%s)", len(errors), errors[0])
    return ParseResult(variants=variants, errors=errors)
