"""23andMe raw data: tab-separated rsid, chromosome, position and genotype.

The real preamble is comment lines, including the "# rsid\tchromosome\t..."
column header, so a header row is usually absent and the call is the fourth
field. "--" is a no-call, D and I mark indels, X, Y and MT calls can be one
letter.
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


def parse_23andme(lines: list[str]) -> ParseResult:
    """Parse a 23andMe raw DNA export into the common Variant schema.

    ``raw_genotype`` is the file's literal call, never cleaned; ``genotype`` is
    the normalized allele list kept as ``Variant.genotype``.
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
            header = columns  # the call is found by name; extra columns are ignored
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
        logger.warning("23andMe parse: %d lines flagged (%s)", len(errors), errors[0])
    return ParseResult(variants=variants, errors=errors)
