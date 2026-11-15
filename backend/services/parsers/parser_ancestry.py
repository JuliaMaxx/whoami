"""AncestryDNA raw data: tab-separated rsid, chromosome, position, allele1 and
allele2 (comma-separated in some converters).

The "#AncestryDNA raw data download" preamble states build 37 and the forward
strand. A no-call is "0\t0", and X, Y, the XY region and MT are numbered 23 to
26.
"""

from fastapi.logger import logger

from backend.models import ParseResult, Variant
from backend.services.parsers.common import (
    VALID_CHROMOSOMES,
    is_standard_rsid,
    literal_call,
    normalize_chromosome,
    normalize_genotype,
    parse_position,
    raw_call,
    read_header,
    split_line,
)


def parse_ancestry(lines: list[str]) -> ParseResult:
    """Parse an AncestryDNA raw data export into the common Variant schema.

    ``raw_genotype`` is allele1 and allele2 joined as written ("A" + "G" is
    "AG", "0" + "0" is "00"), never cleaned; ``genotype`` is the normalized
    allele list kept as ``Variant.genotype``.
    """
    variants: list[Variant] = []
    errors: list[str] = []
    header: dict[str, int] | None = None

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        parts = split_line(line)
        columns = read_header(parts)
        if columns is not None:
            header = columns  # alleles are found by name; extra columns are ignored
            continue

        if len(parts) < 3:
            errors.append(f"Line {line_number}: invalid format")
            continue

        rsid = parts[0].lstrip("\ufeff")
        # MT is 26 in AncestryDNA files; 23, 24 and 25 are mapped by the helper.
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
        # The normalized list stays tolerant (tokens); the ingest reads the literal.
        genotype = normalize_genotype(genotype=raw_call(parts, header))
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
        logger.warning(
            "AncestryDNA parse: %d lines flagged (%s)", len(errors), errors[0]
        )
    return ParseResult(variants=variants, errors=errors)
