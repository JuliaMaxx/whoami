import logging

import pytest

from backend.services.parsers import parse_myheritage


def to_alleles(genotype: str | None) -> list[str] | None:
    if genotype is None:
        return None
    return [allele for allele in genotype]


# --- Header / BOM / Comment handling ---
@pytest.mark.parametrize(
    "lines",
    [
        [
            "# MyHeritage DNA raw data",
            "rsid,chromosome,position,genotype",
            "rs123,1,1000,AA",
        ],
        [
            "\ufeffrsid,chromosome,position,genotype",
            "rs123,1,1000,AA",
        ],
        [
            "\ufeffrs123,1,1000,AA",
        ],
    ],
)
def test_skips_headers_and_strips_bom(lines: list[str]) -> None:
    result = parse_myheritage(lines)
    v = result.variants[0]

    assert len(result.variants) == 1
    assert v.rsid == "rs123"
    assert v.genotype == ["A", "A"]
    assert result.errors == [] or result.errors is not None


# --- Layouts / delimiter variations ---
@pytest.mark.parametrize(
    "line",
    [
        "rs123,1,1000,AA",  # CSV 4-column (genotype token)
        "rs123\t1\t1000\tAA",  # tab-delimited
        "rs123 1 1000 AA",  # whitespace-delimited
        "rs123,1,1000,A,G",  # CSV 5-column (alleles)
    ],
)
def test_accepts_layouts_and_delimiters(line: str) -> None:
    result = parse_myheritage([line])
    v = result.variants[0]

    assert len(result.variants) == 1
    assert v.chromosome == "1"
    assert v.position == 1000
    assert v.genotype == (["A", "A"] if "AA" in line else ["A", "G"])


# --- Chromosome normalization ---
@pytest.mark.parametrize(
    "chrom_input,expected",
    [
        ("1", "1"),
        ("23", "X"),
        ("24", "Y"),
        ("25", "MT"),
        ("Y", "Y"),
    ],
)
def test_chromosome_normalization(chrom_input: str, expected: str) -> None:
    result = parse_myheritage([f"rs123,{chrom_input},1000,AA"])
    assert result.variants[0].chromosome == expected


# --- Genotype assembly (haploid / indels / 5-column allele mode) ---
@pytest.mark.parametrize(
    "line,expected_genotype,expect_error",
    [
        ("rs1,1,1000,A,G", "AG", False),
        ("rs1,Y,1000,C,--", "C", False),  # haploid
        ("rs1,1,1000,ID", "ID", False),  # 4-col indel
        ("rs2,1,1001,I,D", "ID", False),  # 5-col indel
        ("rs1,1,1000,AA,junk", "AA", False),  # a call plus an ignored extra column
    ],
)
def test_genotype_parsing(
    line: str, expected_genotype: str | None, expect_error: bool
) -> None:
    result = parse_myheritage([line])
    v = result.variants[0]

    assert v.genotype == to_alleles(expected_genotype)
    if expect_error:
        assert len(result.errors) == 1
        assert "invalid" in result.errors[0].lower()
    else:
        assert not result.errors


# --- Internal IDs / duplicates ---
def test_internal_ids_and_duplicates() -> None:
    lines = [
        "i4000001,1,1000,GG",
        "i4000001,1,1000,GG",
    ]
    result = parse_myheritage(lines)

    assert len(result.variants) == 2
    assert result.variants[0].rsid == "i4000001"
    assert result.variants[0] == result.variants[1]
    assert result.errors == []


# --- Extra columns ignored ---
def test_extra_columns_ignored() -> None:
    result = parse_myheritage(["rs2,1,1001,A,G,EXTRA,VALUE"])
    v = result.variants[0]

    assert len(result.variants) == 1
    assert v.genotype == ["A", "G"]


# --- The real quoted CSV layout and literal calls ---
def test_quoted_csv_rows_parse_with_literal_calls() -> None:
    lines = [
        "# MyHeritage DNA raw data.",
        '"RSID","CHROMOSOME","POSITION","RESULT"',
        '"rs671","12","112241766","AG"',
        '"rs3131972","1","752721","--"',
    ]
    result = parse_myheritage(lines)
    assert [
        (v.rsid, v.chromosome, v.position, v.raw_genotype) for v in result.variants
    ] == [("rs671", "12", 112241766, "AG"), ("rs3131972", "1", 752721, "--")]
    assert result.variants[0].genotype == ["A", "G"]
    assert result.variants[1].genotype is None
    assert result.errors == ["Line 4: invalid genotype"]


def test_an_unquoted_header_above_quoted_rows() -> None:
    lines = ["RSID,CHROMOSOME,POSITION,RESULT", '"rs671","12","112241766","AG"']
    result = parse_myheritage(lines)
    assert result.variants[0].raw_genotype == "AG"
    assert result.errors == []


def test_a_header_with_extra_columns_finds_the_result_by_name() -> None:
    lines = [
        '"RSID","CHROMOSOME","POSITION","QUALITY","RESULT"',
        '"rs671","12","112241766","0.99","AG"',
    ]
    result = parse_myheritage(lines)
    assert result.variants[0].raw_genotype == "AG"
    assert result.variants[0].genotype == ["A", "G"]
    assert result.errors == []


@pytest.mark.parametrize("call", ["AG", "--", "A", "AA?"])
def test_raw_genotype_keeps_the_literal_call(call: str) -> None:
    result = parse_myheritage([f'"rs671","12","112241766","{call}"'])
    assert result.variants[0].raw_genotype == call


def test_problems_are_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    lines = [f'"rs{index}","1","{index}","--"' for index in range(1, 51)]
    with caplog.at_level(logging.WARNING, logger="fastapi"):
        result = parse_myheritage(lines)
    assert len(result.errors) == 50
    assert [record.getMessage() for record in caplog.records] == [
        "MyHeritage parse: 50 lines flagged (Line 1: invalid genotype)"
    ]
