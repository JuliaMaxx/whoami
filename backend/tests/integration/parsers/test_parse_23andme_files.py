from pathlib import Path

from backend.services.parsers import parse_23andme


def to_alleles(genotype: str | None) -> list[str] | None:
    if genotype is None:
        return None
    return [allele for allele in genotype]


def load_lines(path: str) -> list[str]:
    sample_path = Path(__file__).resolve().parents[2] / path
    with open(sample_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.readlines()


def test_parse_23andme_valid_file() -> None:
    lines = load_lines("dna_samples/23andme/23andme_valid.txt")
    result = parse_23andme(lines)

    assert len(result.variants) == 3
    assert result.errors == []

    # Spot-check
    assert result.variants[0].genotype == ["A", "A"]
    assert result.variants[-1].chromosome == "1"


def test_parse_23andme_edge_file() -> None:
    lines = load_lines("dna_samples/23andme/23andme_edge.txt")
    result = parse_23andme(lines)

    # The non-positive coordinate is structurally invalid and is dropped.
    assert len(result.variants) == 5

    assert len(result.errors) == 2

    # Spot-check
    assert result.variants[0].genotype == ["A"]  # haploid
    assert result.variants[1].rsid == "."  # missing rsid allowed
    assert result.variants[2].genotype is None  # missing genotype
    assert result.variants[4].genotype == ["I", "D"]  # indel normalization


def test_parse_23andme_messy_file() -> None:
    lines = load_lines("dna_samples/23andme/23andme_messy.txt")
    result = parse_23andme(lines)

    assert len(result.variants) == 5
    assert len(result.errors) == 2

    # normalization
    assert result.variants[0].genotype == ["A", "A"]

    # invalid genotype handled
    assert any(v.genotype is None for v in result.variants)

    # garbage line dropped
    assert all(v.rsid != "bad" for v in result.variants)


def test_parse_23andme_broken_file() -> None:
    lines = load_lines("dna_samples/23andme/23andme_broken.txt")
    result = parse_23andme(lines)

    # All structurally invalid → drop
    assert len(result.variants) == 0
    assert len(result.errors) == 5


def test_parse_23andme_empty_file() -> None:
    result = parse_23andme([])

    assert result.variants == []
    assert result.errors == []


def test_parse_23andme_traits_fixture_keeps_literal_calls() -> None:
    lines = load_lines("dna_samples/23andme/23andme_traits.txt")
    result = parse_23andme(lines)

    assert len(result.variants) == 13
    # The two "--" rows are no-calls: soft errors, rows kept.
    assert result.errors == ["Line 22: invalid genotype", "Line 23: invalid genotype"]
    by_rsid = {v.rsid: v for v in result.variants}
    assert by_rsid["rs671"].raw_genotype == "AG"
    assert by_rsid["rs671"].genotype == ["A", "G"]
    assert by_rsid["rs671"].chromosome == "12"
    assert by_rsid["rs671"].position == 112241766
    assert by_rsid["rs13328684"].raw_genotype == "--"
    assert by_rsid["rs13328684"].genotype is None
    assert by_rsid["rs4030303"].raw_genotype == "DI"  # indel
    assert by_rsid["i3000001"].raw_genotype == "A"  # single-letter MT call
