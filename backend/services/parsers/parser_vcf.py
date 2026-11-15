"""Single-sample VCF: SNVs only, explicit missing calls, one sample column.

A VCF row names its call by index ("0/1"), so the literal call handed to ingest
is the indexes translated to the REF/ALT letters: "GA" for an SNV row, "G." or
".." when an allele is missing, "A" for a haploid call. An indel or symbolic
row keeps its called sequences joined with "/" ("GAT/G") so ingest classifies
it as unsupported, never as a clean call. A site absent from the file is
missing, not homozygous reference; ingest refuses multi-sample files before
parsing and the genome build comes from the ``##reference`` line or the
position, never from this parser.
"""

import re

from fastapi.logger import logger

from backend.models import ParseResult, Variant
from backend.services.parsers.common import (
    VALID_CHROMOSOMES,
    is_standard_rsid,
    normalize_chromosome,
    normalize_genotype,
    parse_position,
)

# CHROM POS ID REF ALT QUAL FILTER INFO FORMAT and one sample column.
MIN_COLUMNS = 10
MISSING = "."
_BASE = re.compile(r"[ACGT]", re.IGNORECASE)


def _gt(format_field: str, sample_field: str) -> str | None:
    """The sample's GT value, found by name anywhere in FORMAT.

    Trailing sample fields may be dropped (VCF 4.x), so a sample shorter than
    FORMAT is read up to its end and a dropped GT is ".". None when FORMAT has
    no GT; the sample text itself when it has more fields than FORMAT."""
    keys = format_field.split(":")
    values = sample_field.split(":")
    if "GT" not in keys:
        return None
    if len(values) > len(keys):
        return sample_field
    index = keys.index("GT")
    return values[index] if index < len(values) else MISSING


def _called_alleles(gt: str, ref: str, alts: list[str]) -> list[str] | None:
    """The REF/ALT sequences a GT field names, "." for a missing allele.

    Phased "|" counts like "/". None when an index is not a number or names an
    allele the row does not have."""
    sequences = [ref, *alts]
    alleles: list[str] = []
    for index in gt.replace("|", "/").split("/"):
        if index == MISSING:
            alleles.append(MISSING)
        elif index.isdigit() and int(index) < len(sequences):
            alleles.append(sequences[int(index)])
        else:
            return None
    return alleles


def _raw_call(gt: str, ref: str, alts: list[str]) -> tuple[str, list[str] | None]:
    """The literal call for ingest and the normalized alleles (``Variant.genotype``).

    SNV row (REF and every ALT one base): the letters joined, "GA", "G.", "A".
    Any other row: the called sequences joined with "/", "GAT/G", which ingest
    marks unsupported. A GT that cannot be read stays as written."""
    alleles = _called_alleles(gt, ref, alts)
    if alleles is None:
        return gt, None
    if not all(_BASE.fullmatch(sequence) for sequence in (ref, *alts)):
        return "/".join(alleles), None
    letters = "".join(allele for allele in alleles if allele != MISSING)
    return "".join(alleles), normalize_genotype(genotype=letters)


def parse_vcf(lines: list[str]) -> ParseResult:
    """Parse a single-sample VCF (4.0 to 4.3) into the common Variant schema.

    Too few columns, an unknown chromosome or a bad position drop the row; an
    unreadable rsID or call keeps the row with an error. Only the first sample
    column is read. Rows are tab-separated by the specification; space or comma
    separated rows are tolerated."""
    variants: list[Variant] = []
    errors: list[str] = []

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < MIN_COLUMNS:
            parts = [part for part in re.split(r"[,\t\s]+", line) if part]
        if len(parts) < MIN_COLUMNS:
            errors.append(f"Line {line_number}: invalid format")
            continue

        chromosome = normalize_chromosome(parts[0])
        if chromosome not in VALID_CHROMOSOMES:
            errors.append(f"Line {line_number}: invalid chromosome")
            continue
        try:
            position = parse_position(parts[1])
        except ValueError:
            errors.append(f"Line {line_number}: invalid position")
            continue

        # "rs999;rs671": every ID names the same call.
        rsids = [name for name in parts[2].lstrip("\ufeff").split(";") if name]
        rsids = rsids or ["."]
        if not all(is_standard_rsid(rsid) for rsid in rsids):
            errors.append(f"Line {line_number}: invalid rsid")

        ref = parts[3]
        alts = [alt for alt in parts[4].split(",") if alt and alt != MISSING]
        raw_genotype: str | None = None
        genotype: list[str] | None = None
        gt = _gt(parts[8], parts[9])
        if gt is not None:
            raw_genotype, genotype = _raw_call(gt, ref, alts)
        if genotype is None:
            errors.append(f"Line {line_number}: invalid genotype")

        variants.extend(
            Variant(
                rsid=rsid,
                chromosome=chromosome,
                position=position,
                genotype=genotype,
                raw_genotype=raw_genotype,
                reference_allele=ref.upper(),
            )
            for rsid in rsids
        )

    if errors:
        # One summary line; a real file has thousands of no-call rows.
        logger.warning("VCF parse: %d lines flagged (%s)", len(errors), errors[0])
    return ParseResult(variants=variants, errors=errors)
