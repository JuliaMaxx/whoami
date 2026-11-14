from fastapi.logger import logger

from backend.models import ParseResult, Variant
from backend.services.parsers.common import (
    VALID_CHROMOSOMES,
    is_standard_rsid,
    normalize_chromosome,
    normalize_genotype,
    parse_position,
    split_line,
)


def _is_header_row(parts: list[str]) -> bool:
    if not parts:
        return False
    return parts[0].lstrip("\ufeff").strip().lower() == "rsid"


def parse_23andme(lines: list[str]) -> ParseResult:
    """
    Parse a 23andMe raw DNA export into the common Variant schema.

    Supports:
    - rsid, chromosome, position, genotype
    - standard 23andMe format
    """
    variants: list[Variant] = []
    errors: list[str] = []

    header_skipped = False

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()

        if not line or line.startswith("#"):
            continue

        parts = split_line(line)

        if not header_skipped and _is_header_row(parts):
            header_skipped = True
            continue

        if len(parts) < 3:
            errors.append(f"Line {line_number}: invalid format")
            continue

        rsid, chrom, pos = parts[0], parts[1], parts[2]
        rsid = rsid.lstrip("\ufeff")

        chrom = normalize_chromosome(chrom)

        if chrom not in VALID_CHROMOSOMES:
            errors.append(f"Line {line_number}: invalid chromosome")
            continue

        try:
            position = parse_position(pos)
        except ValueError:
            errors.append(f"Line {line_number}: invalid position")
            continue

        if not is_standard_rsid(rsid):
            errors.append(f"Line {line_number}: invalid rsid")

        genotype = normalize_genotype(genotype=parts[3]) if len(parts) > 3 else None
        # Keep the complete TSV field even when tolerant splitting loses characters.
        tab_fields = raw_line.rstrip("\r\n").split("\t")
        raw_genotype = (
            tab_fields[3]
            if len(tab_fields) > 3
            else parts[3] if len(parts) > 3 else None
        )
        if genotype is None:
            errors.append(f"Line {line_number}: invalid genotype")

        variants.append(
            Variant(
                rsid=rsid,
                chromosome=chrom,
                position=position,
                genotype=genotype,
                raw_genotype=raw_genotype,
            )
        )

    if errors:
        # One summary line; a real file has thousands of no-call rows.
        logger.warning("23andMe parse: %d lines flagged (%s)", len(errors), errors[0])
    return ParseResult(variants=variants, errors=errors)
