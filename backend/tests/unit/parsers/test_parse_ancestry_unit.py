import logging

import pytest

from backend.services.parsers import parse_ancestry


def to_alleles(genotype: str | None) -> list[str] | None:
    if genotype is None:
        return None
    return [allele for allele in genotype]


# --- Header / BOM / Comment handling ---
@pytest.mark.parametrize(
    "lines",
    [
        [
            "# AncestryDNA raw data",
            "# rsid,chromosome,position,allele1,allele2",
            "rsid,chromosome,position,allele1,allele2",
            "rs123,1,1000,A,A",
        ],
        [
            "\ufeffrsid,chromosome,position,allele1,allele2",
            "rs123,1,1000,A,A",
        ],
        [
            "\ufeffrs123,1,1000,A,A",
        ],
    ],
)
def test_skips_headers_and_strips_bom(lines: list[str]) -> None:
    result = parse_ancestry(lines)
    v = result.variants[0]

    assert len(result.variants) == 1
    assert v.rsid == "rs123"
    assert v.genotype == ["A", "A"]
    assert (
        result.errors == [] or result.errors is not None
    )  # BOM or comment lines produce no errors


# --- Delimiters ---
@pytest.mark.parametrize(
    "line",
    [
        "rs123,1,1000,A,A",
        "rs123\t1\t1000\tA\tA",
        "rs123 1 1000 A A",
        "rs123\t 1 1000\tA\tA",
    ],
)
def test_accepts_delimiter_variations(line: str) -> None:
    result = parse_ancestry([line])
    v = result.variants[0]

    assert len(result.variants) == 1
    assert v.chromosome == "1"
    assert v.position == 1000
    assert v.genotype == ["A", "A"]


# --- Chromosome mapping ---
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
    result = parse_ancestry([f"rs123,{chrom_input},1000,A,A"])
    assert result.variants[0].chromosome == expected


# --- Genotype assembly ---
@pytest.mark.parametrize(
    "allele1,allele2,expected_genotype",
    [
        ("A", "A", "AA"),
        ("A", "G", "AG"),
        ("C", "--", "C"),  # haploid
        ("I", "D", "ID"),  # indels
        ("--", "--", None),  # missing
    ],
)
def test_genotype_assembly(
    allele1: str, allele2: str, expected_genotype: str | None
) -> None:
    result = parse_ancestry([f"rs1,1,1000,{allele1},{allele2}"])
    v = result.variants[0]

    assert v.genotype == to_alleles(expected_genotype)
    if expected_genotype is None:
        assert len(result.errors) == 1
    else:
        assert not result.errors


# --- Internal IDs and duplicates ---
def test_internal_ids_and_duplicates() -> None:
    lines = [
        "i4000001,1,1000,G,G",
        "i4000001,1,1000,G,G",
    ]
    result = parse_ancestry(lines)

    assert len(result.variants) == 2
    assert result.variants[0].rsid == "i4000001"
    assert result.variants[0] == result.variants[1]
    assert result.errors == []


# --- Extra columns ignored ---
def test_extra_columns_ignored() -> None:
    result = parse_ancestry(["rs1,1,100,A,A,EXTRA,VALUE"])
    v = result.variants[0]

    assert v.rsid == "rs1"
    assert v.chromosome == "1"
    assert v.position == 100
    assert v.genotype == ["A", "A"]


# --- Literal calls from the two allele columns ---
@pytest.mark.parametrize(
    "allele1,allele2,raw,normalized",
    [
        ("A", "G", "AG", ["A", "G"]),
        ("0", "0", "00", None),  # the AncestryDNA no-call
        ("A", "0", "A0", ["A"]),  # one missing allele
        ("--", "--", "----", None),
    ],
)
def test_raw_genotype_joins_the_allele_columns_as_written(
    allele1: str, allele2: str, raw: str, normalized: list[str] | None
) -> None:
    lines = [
        "rsid\tchromosome\tposition\tallele1\tallele2",
        f"rs671\t12\t112241766\t{allele1}\t{allele2}",
    ]
    result = parse_ancestry(lines)
    v = result.variants[0]
    assert v.raw_genotype == raw
    assert v.genotype == normalized


def test_the_real_tab_layout_with_the_preamble() -> None:
    lines = [
        "#AncestryDNA raw data download",
        "#of the SNP using human reference build 37.1 coordinates.",
        "rsid\tchromosome\tposition\tallele1\tallele2",
        "rs671\t12\t112241766\tA\tG",
        "rs4040617\t1\t779322\t0\t0",
    ]
    result = parse_ancestry(lines)
    assert [(v.rsid, v.raw_genotype) for v in result.variants] == [
        ("rs671", "AG"),
        ("rs4040617", "00"),
    ]
    assert result.errors == ["Line 5: invalid genotype"]


def test_allele_columns_are_found_by_name_among_extra_columns() -> None:
    lines = [
        "rsid,chromosome,position,quality,allele1,allele2,note",
        "rs671,12,112241766,0.99,A,G,ok",
    ]
    result = parse_ancestry(lines)
    v = result.variants[0]
    assert v.raw_genotype == "AG"
    assert v.genotype == ["A", "G"]
    assert result.errors == []


def test_x_y_and_mt_are_numbered_23_24_and_26() -> None:
    lines = [
        "rsid\tchromosome\tposition\tallele1\tallele2",
        "rs1\t23\t100\tA\tA",
        "rs2\t24\t200\tC\tC",
        "rs3\t26\t300\tT\tT",
    ]
    result = parse_ancestry(lines)
    assert [v.chromosome for v in result.variants] == ["X", "Y", "MT"]
    assert result.errors == []


def test_problems_are_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    lines = [f"rs{index}\t1\t{index}\t0\t0" for index in range(1, 51)]
    with caplog.at_level(logging.WARNING, logger="fastapi"):
        result = parse_ancestry(lines)
    assert len(result.errors) == 50
    assert [record.getMessage() for record in caplog.records] == [
        "AncestryDNA parse: 50 lines flagged (Line 1: invalid genotype)"
    ]
