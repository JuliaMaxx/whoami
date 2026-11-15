import logging

import pytest

from backend.services.parsers import parse_23andme


def to_alleles(genotype: str | None) -> list[str] | None:
    if genotype is None:
        return None
    return [allele for allele in genotype]


# --- Header / BOM / Comment handling ---
def test_skips_headers_and_comments() -> None:
    lines = [
        "# comment line",
        "\ufeffrsid\tchromosome\tposition\tgenotype",
        "rs123\t1\t1000\tAA",
    ]
    result = parse_23andme(lines)

    assert len(result.variants) == 1
    assert result.variants[0].rsid == "rs123"
    assert result.errors == []


# --- Delimiter variations ---
@pytest.mark.parametrize(
    "line",
    [
        "rs123\t1\t1000\tAA",  # standard tab
        "rs123 1 1000 AA",  # spaces
        "rs123\t 1   1000\tAA",  # mixed tabs + spaces
    ],
)
def test_accepts_delimiter_variations(line: str) -> None:
    result = parse_23andme([line])

    assert len(result.variants) == 1
    v = result.variants[0]
    assert v.chromosome == "1"
    assert v.position == 1000
    assert v.genotype == ["A", "A"]


# --- Chromosome normalization ---
@pytest.mark.parametrize(
    "chrom_input,expected",
    [
        ("1", "1"),
        ("23", "X"),
        ("24", "Y"),
        ("25", "MT"),
    ],
)
def test_chromosome_normalization(chrom_input: str, expected: str) -> None:
    result = parse_23andme([f"rs123\t{chrom_input}\t1000\tAA"])
    assert result.variants[0].chromosome == expected


# --- rsid handling ---
@pytest.mark.parametrize(
    "rsid_input,expected_count",
    [
        ("rs123", 1),
        ("i4000001", 1),  # internal id
        (".", 1),  # VCF-compatible placeholder
        ("rsABC", 1),  # invalid but preserved
    ],
)
def test_rsid_validation(rsid_input: str, expected_count: int) -> None:
    result = parse_23andme([f"{rsid_input}\t1\t1000\tAA"])
    assert len(result.variants) == expected_count


# --- Position validation ---
@pytest.mark.parametrize(
    "position_input,keep_row",
    [
        ("1000", True),
        ("-100", False),  # genomic coordinates are positive and 1-based
        ("abc", False),  # invalid → drop
    ],
)
def test_position_validation(position_input: str, keep_row: bool) -> None:
    result = parse_23andme([f"rs123\t1\t{position_input}\tAA"])
    assert (len(result.variants) == 1) == keep_row
    if not keep_row:
        assert len(result.errors) == 1


# --- Genotype normalization / tolerance ---
@pytest.mark.parametrize(
    "genotype_input,expected_genotype,expect_error",
    [
        ("AA", "AA", False),
        ("ag", "AG", False),  # case normalization
        ("--", None, True),  # missing → None + error
        ("ZZ", None, True),  # invalid → None + error
        ("A", "A", False),  # haploid
        ("A-", "A", False),  # partial haploid
        (".", None, True),  # missing
    ],
)
def test_genotype_handling(
    genotype_input: str, expected_genotype: str | None, expect_error: bool
) -> None:
    result = parse_23andme([f"rs123\t1\t1000\t{genotype_input}"])
    v = result.variants[0]
    assert v.genotype == to_alleles(expected_genotype)
    if expect_error:
        assert len(result.errors) == 1
    else:
        assert not result.errors


# --- Invalid rows produce errors but parser continues ---
def test_mixed_valid_and_invalid_rows() -> None:
    lines = [
        "rs123\t1\t1000\tAA",
        "bad_line",
        "rs456\t23\t2000\tCC",
        "# comment",
        "rs789\t25\t3000\tGG",
        "rs000\tbad\t1000\tAA",
    ]
    result = parse_23andme(lines)

    # Only valid structure rows are preserved
    assert len(result.variants) == 3
    # All invalid lines produce errors, comment is not an error
    assert len(result.errors) == 2


# --- Duplicates preserved ---
def test_duplicates_preserved() -> None:
    lines = [
        "rs123\t1\t1000\tAA",
        "rs123\t1\t1000\tAA",
    ]
    result = parse_23andme(lines)
    assert len(result.variants) == 2
    assert result.variants[0] == result.variants[1]


# --- Extra columns ignored ---
def test_extra_columns_are_ignored() -> None:
    lines = ["rs123\t1\t1000\tAA\tEXTRA\tANOTHER"]
    result = parse_23andme(lines)
    v = result.variants[0]
    assert v.rsid == "rs123"
    assert v.chromosome == "1"
    assert v.position == 1000
    assert v.genotype == ["A", "A"]


@pytest.mark.parametrize(
    "raw,normalized",
    [
        ("GA", ["G", "A"]),
        ("ag", ["A", "G"]),
        ("AA?", ["A", "A"]),
        ("AAZ", ["A", "A"]),
        ("A-", ["A"]),
        ("--", None),
        ("ZZ", None),
        ("AA Z", ["A", "A"]),
    ],
)
def test_raw_genotype_is_retained_without_changing_tolerant_parsing(
    raw: str, normalized: list[str] | None
) -> None:
    result = parse_23andme([f"rs123\t1\t1000\t{raw}"])
    assert result.variants[0].raw_genotype == raw
    assert result.variants[0].genotype == normalized


def test_a_tab_field_is_kept_whole_but_space_separated_tokens_are_columns() -> None:
    # The malformed call "AA Z" survives in a tab-separated row; in a
    # space-separated row the fields cannot be told apart and "Z" is an
    # ignored extra column.
    tab_row = parse_23andme(["rs123\t1\t1000\tAA Z"])
    assert tab_row.variants[0].raw_genotype == "AA Z"
    space_row = parse_23andme(["rs123 1 1000 AA Z"])
    assert space_row.variants[0].raw_genotype == "AA"


# --- Literal calls, the comment header and columns found by name ---
@pytest.mark.parametrize("call", ["AG", "--", "DI", "II", "A"])
def test_raw_genotype_keeps_the_literal_call(call: str) -> None:
    result = parse_23andme([f"rs123\t1\t1000\t{call}"])
    assert result.variants[0].raw_genotype == call


def test_the_real_comment_header_leaves_the_call_in_the_fourth_field() -> None:
    lines = [
        "# rsid\tchromosome\tposition\tgenotype",
        "rs671\t12\t112241766\tAG",
        "rs13328684\t1\t74792\t--",
    ]
    result = parse_23andme(lines)
    assert [v.raw_genotype for v in result.variants] == ["AG", "--"]
    assert result.variants[0].genotype == ["A", "G"]
    assert result.variants[1].genotype is None
    assert result.errors == ["Line 3: invalid genotype"]


def test_a_header_with_extra_columns_finds_the_genotype_by_name() -> None:
    lines = [
        "rsid\tchromosome\tposition\tgenotype\tquality",
        "rs671\t12\t112241766\tAG\t99",
        "rs2\t1\t200\t--\t0",
    ]
    result = parse_23andme(lines)
    assert [v.raw_genotype for v in result.variants] == ["AG", "--"]
    assert result.variants[0].genotype == ["A", "G"]
    assert result.errors == ["Line 3: invalid genotype"]


def test_problems_are_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    lines = [f"rs{index}\t1\t{index}\t--" for index in range(1, 51)]
    with caplog.at_level(logging.WARNING, logger="fastapi"):
        result = parse_23andme(lines)
    assert len(result.errors) == 50
    assert [record.getMessage() for record in caplog.records] == [
        "23andMe parse: 50 lines flagged (Line 1: invalid genotype)"
    ]
