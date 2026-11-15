import csv
import re

VALID_CHROMOSOMES = {str(i) for i in range(1, 23)} | {"X", "Y", "XY", "MT", "M"}

MISSING_ALLELE = {"", "--", "NA", "N", ".", "0"}

# Column names that hold the call in one field, in order of preference.
GENOTYPE_COLUMNS = ("genotype", "result", "call", "alleles")
_ALLELE_FIELD = re.compile(r"^(?:[ACGTDI0.?-]|--)$", re.IGNORECASE)


def normalize_chromosome(chrom: str) -> str:
    chrom = chrom.strip().upper().replace("CHR", "")
    if chrom == "M":
        return "MT"
    # AncestryDNA numbers X, Y, the pseudoautosomal XY region and MT 23 to 26.
    if chrom == "23":
        return "X"
    if chrom == "24":
        return "Y"
    if chrom == "25":
        return "XY"
    if chrom == "26":
        return "MT"
    return chrom


def parse_position(value: str) -> int:
    """Return a positive 1-based genomic coordinate or raise ValueError."""
    position = int(value)
    if position < 1:
        raise ValueError("genomic positions are 1-based and must be positive")
    return position


def _is_missing_allele(allele: str) -> bool:
    return allele.strip().upper() in MISSING_ALLELE


def is_standard_rsid(rsid: str) -> bool:
    r = rsid.strip().lstrip("﻿")
    if r == ".":
        return True
    return bool(re.match(r"^(rs|i)\d+$", r, re.IGNORECASE))


def split_line(line: str) -> list[str]:
    """Fields of one row: quoted CSV, plain CSV, tabs or whitespace.

    MyHeritage quotes every field; a quoted field never splits on its own
    commas. Empty fields are dropped so ``rs1,1,100,`` has three parts."""
    text = line.strip().replace("\\t", "\t")
    if "," in text or '"' in text:
        try:
            fields = next(csv.reader([text], skipinitialspace=True))
        except (csv.Error, StopIteration):
            fields = text.split(",")
    else:
        fields = [text]
    parts: list[str] = []
    for field in fields:
        parts.extend(part for part in re.split(r"[\t\s]+", field.strip()) if part)
    return parts


def read_header(parts: list[str]) -> dict[str, int] | None:
    """Column index by lowercase name when the row is a header, else ``None``."""
    if not parts:
        return None
    names = [part.lstrip("﻿#").strip().lower() for part in parts]
    if names[0] != "rsid":
        return None
    return {name: index for index, name in enumerate(names) if name}


def raw_call(parts: list[str], header: dict[str, int] | None) -> str | None:
    """The provider's literal call for a row, never cleaned.

    With a header, the genotype column or the two allele columns (joined) are
    used, so extra columns cannot be mistaken for alleles. Without one, two
    single-character fields after the position are read as split alleles."""
    if header:
        if "allele1" in header and "allele2" in header:
            first, second = header["allele1"], header["allele2"]
            if first >= len(parts):
                return None
            one = parts[first]
            if second >= len(parts):
                # allele2 is absent: one readable allele is a partial call,
                # anything else is unusable.
                return one + "?" if _ALLELE_FIELD.fullmatch(one) else one + "/"
            two = parts[second]
            if _ALLELE_FIELD.fullmatch(one) and _ALLELE_FIELD.fullmatch(two):
                return one + two
            # "AG" in allele1 or an empty allele2: keep the separator so the
            # call can never read as a clean genotype.
            return f"{one}/{two}"
        for name in GENOTYPE_COLUMNS:
            index = header.get(name)
            if index is not None:
                return parts[index] if index < len(parts) else None
    if (
        len(parts) >= 5
        and _ALLELE_FIELD.fullmatch(parts[3])
        and _ALLELE_FIELD.fullmatch(parts[4])
    ):
        return parts[3] + parts[4]
    return parts[3] if len(parts) >= 4 else None


def split_fields(line: str) -> list[str]:
    """The provider's own fields: tabs when the line has tabs, CSV when it has
    commas or quotes, else whitespace. A field keeps its inner spaces, so junk
    inside a call ("AA Z") survives instead of being split into tokens."""
    text = line.rstrip("\r\n").replace("\\t", "\t")
    if "\t" in text:
        return [field.strip() for field in text.split("\t")]
    if "," in text or '"' in text:
        try:
            fields = next(csv.reader([text], skipinitialspace=True))
        except (csv.Error, StopIteration):
            fields = text.split(",")
        return [field.strip() for field in fields]
    return text.split()


def literal_call(
    line: str, header: dict[str, int] | None, parts: list[str]
) -> str | None:
    """The literal call text of one row, for ``Variant.raw_genotype``.

    Reads the provider's own field so that a malformed call is never cleaned
    into a valid one. A tab-separated row whose fields do not line up with the
    columns (an empty or shifted column) is returned as unusable text; for
    other layouts the tolerant tokens are used."""
    fields = split_fields(line)
    if "\t" in line.replace("\\t", "\t"):
        if fields[:3] != parts[:3]:
            return " | ".join(fields)
        return raw_call(fields, header)
    needed = 4
    if header:
        if "allele1" in header and "allele2" in header:
            needed = max(header["allele1"], header["allele2"]) + 1
        else:
            named = [header[name] for name in GENOTYPE_COLUMNS if name in header]
            needed = named[0] + 1 if named else 4
    if len(fields) >= needed and fields[:3] == parts[:3]:
        return raw_call(fields, header)
    return raw_call(parts, header)


_VALID_ALLELE_RE = re.compile(r"^[ACGTID]$")
_VALID_GENOTYPE_RE = re.compile(r"^[ACGTID]{1,2}$")


def normalize_genotype(
    genotype: str | None = None,
    allele1: str | None = None,
    allele2: str | None = None,
) -> list[str] | None:
    """
    Universal genotype normalizer.

    Supports:
    - Single string genotype (e.g. "AG", "A", "DD")
    - Split alleles (Ancestry-style: allele1 + allele2)

    Future-proof:
    - Can easily extend to N alleles or phased data later

    Rules:
    - Preserve valid data whenever possible
    - Drop missing alleles
    - Return None only if nothing valid remains
    """

    alleles: list[str] = []

    # ---- Case 1: Split alleles (Ancestry, VCF-style fields, etc.)
    if allele1 is not None or allele2 is not None:
        for raw in (allele1, allele2):
            if raw is None:
                continue

            a = raw.strip().upper()

            if _is_missing_allele(a):
                continue

            if not _VALID_ALLELE_RE.fullmatch(a):
                return None
            alleles.append(a)

        # if both missing → None
        if not alleles:
            return None

        return alleles

    # ---- Case 2: Single genotype string
    if genotype is None:
        return None

    g = genotype.strip().upper()

    if _is_missing_allele(g):
        return None

    # Fast path: already clean
    if _VALID_GENOTYPE_RE.fullmatch(g):
        return list(g)

    # Fallback: extract valid alleles
    for char in g:
        if not _is_missing_allele(char) and _VALID_ALLELE_RE.fullmatch(char):
            alleles.append(char)

    if not alleles:
        return None

    return alleles


def tolerant_genotype(
    parts: list[str], header: dict[str, int] | None, raw: str | None
) -> list[str] | None:
    """The tolerant normalized allele list stored as ``Variant.genotype``.

    Split-allele rows keep their per-allele validation ("A","Z" is invalid, not
    "A"); every other row is normalized from the literal call."""
    if header is not None and "allele1" in header and "allele2" in header:
        first, second = header["allele1"], header["allele2"]
        return normalize_genotype(
            allele1=parts[first] if first < len(parts) else "",
            allele2=parts[second] if second < len(parts) else "",
        )
    if header is None and len(parts) >= 5:
        return normalize_genotype(allele1=parts[3], allele2=parts[4])
    return normalize_genotype(genotype=raw)
