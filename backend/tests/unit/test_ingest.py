"""Reading a 23andMe file the way the product does: the verbatim v5 preamble (with
fictional rows), no-call rows, malformed rows and the single-call classifier."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import (
    MAX_DIAGNOSTICS,
    PROFILES,
    call_status,
    declared_build,
    observe,
    read_upload,
)

ROOT = Path(__file__).resolve().parents[3]
PREAMBLE = ROOT / "backend/tests/dna_samples/23andme_v5_preamble.txt"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"


@pytest.fixture
def rs671() -> Marker:
    entry = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    marker = entry.marker("rs671")
    assert marker is not None
    return marker


def preamble_lines() -> list[str]:
    return PREAMBLE.read_text(encoding="utf-8").split("\n")


def test_real_preamble_reads_clean_and_declares_build_37(rs671: Marker) -> None:
    upload = read_upload(preamble_lines())
    assert upload.provider == "23andme"
    assert upload.genome_build == "GRCh37", "'assembly builds:' is not a build"
    assert upload.orientation == "forward"
    assert upload.diagnostics == []
    assert upload.rows_read == 9 and upload.invalid_rsids == frozenset()
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh37"


def test_declared_build_is_cross_checked_against_the_position(rs671: Marker) -> None:
    lines = [
        line.replace("12\t112241766\tAG", "12\t111803962\tAG")
        for line in preamble_lines()
    ]
    observation = observe(read_upload(lines), rs671)
    assert observation.status == "build_mismatch"
    assert "declares GRCh37" in observation.note


def test_no_call_rows_are_calls_not_diagnostics(rs671: Marker) -> None:
    lines = preamble_lines()
    lines += [f"rs9{index:08d}\t3\t{1000 + index}\t--" for index in range(500)]
    lines[lines.index("rs671\t12\t112241766\tAG")] = "rs671\t12\t112241766\t--"
    upload = read_upload(lines)
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "no_call"


def test_structural_problems_are_reported_but_capped() -> None:
    lines = preamble_lines()
    lines += [f"rs8{index:08d}\t4" for index in range(MAX_DIAGNOSTICS + 10)]
    upload = read_upload(lines)
    assert len(upload.diagnostics) == MAX_DIAGNOSTICS + 1
    assert upload.diagnostics[0] == "Line 31: invalid format"
    assert upload.diagnostics[-1] == "... and 10 more lines with problems."


@pytest.mark.parametrize(
    "genotype,status",
    [
        (None, "no_call"),
        ("", "no_call"),
        ("--", "no_call"),
        ("-", "no_call"),
        ("A-", "partial"),
        ("A?", "partial"),
        ("A", "unsupported"),
        ("DD", "unsupported"),
        ("ACG", "unsupported"),
        ("NN", "unsupported"),
        ("AG", "found"),
    ],
)
def test_call_status(genotype: str | None, status: str) -> None:
    assert call_status(genotype) == status


def test_unknown_strand_wording_is_kept_as_unknown() -> None:
    lines = [line.replace("plus strand", "unknown strand") for line in preamble_lines()]
    assert read_upload(lines).orientation == "unknown"


@pytest.mark.parametrize(
    "genotype,status",
    [
        ("00", "no_call"),
        ("..", "no_call"),
        ("A0", "partial"),
        ("A.", "partial"),
        ("GAT/G", "unsupported"),
        ("0/1", "unsupported"),
    ],
)
def test_call_status_across_provider_conventions(genotype: str, status: str) -> None:
    assert call_status(genotype) == status


@pytest.mark.parametrize(
    "header,build",
    [
        ("# we are using reference human assembly build 37", "GRCh37"),
        ("##reference=file:///data/GRCh38.p14.fa", "GRCh38"),
        ("##reference=hg19", "GRCh37"),
        ("##reference=file:///ref/human_g1k_v37.fasta", "GRCh37"),
        ("##reference=hs37d5", "GRCh37"),
        (
            "# build 38 export\n# more information on reference human assembly builds:",
            "GRCh38",
        ),
        ("# nothing declared", None),
    ],
)
def test_declared_build_variants(header: str, build: str | None) -> None:
    diagnostics: list[str] = []
    assert declared_build(header, diagnostics) == build
    assert diagnostics == []


def test_conflicting_or_unknown_builds_are_reported() -> None:
    diagnostics: list[str] = []
    assert declared_build("# build 37\n# grch38", diagnostics) is None
    assert diagnostics == ["Conflicting genome build header lines."]
    diagnostics = []
    assert declared_build("# build 36", diagnostics) is None
    assert diagnostics == ["Unrecognized genome build header: 36."]


def test_quoted_myheritage_rows_read_and_the_profile_is_reported(rs671: Marker) -> None:
    lines = [
        "# MyHeritage DNA raw data.",
        '"RSID","CHROMOSOME","POSITION","RESULT"',
        '"rs671","12","112241766","AG"',
        '"rs99999991","2","202","--"',
    ]
    upload = read_upload(lines)
    assert upload.provider == "myheritage" and upload.provider_label == "MyHeritage"
    assert upload.genome_build is None and upload.orientation == "forward"
    assert upload.diagnostics == [] and upload.rows_read == 2
    assert observe(upload, rs671).genotype == "AG"


def test_a_grch38_file_is_recognized_by_position_without_a_header(
    rs671: Marker,
) -> None:
    lines = [
        "RSID,Chromosome,Position,Result",
        "rs671,12,111803962,AG",
    ]
    upload = read_upload(lines)
    assert upload.provider == "ftdna" and upload.genome_build is None
    found = observe(upload, rs671)
    assert found.status == "found" and found.genome_build == "GRCh38"


def test_multi_sample_vcf_is_refused_and_unknown_formats_too() -> None:
    vcf = [
        "##fileformat=VCFv4.2",
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2",
        "12\t112241766\trs671\tG\tA\t.\tPASS\t.\tGT\t0/1\t0/0",
    ]
    with pytest.raises(ValueError, match="multi-sample"):
        read_upload(vcf)
    with pytest.raises(ValueError, match="Unsupported DNA format"):
        read_upload(["just some text", "and more"])
    with pytest.raises(ValueError, match="Unsupported DNA format"):
        read_upload(["", "  "])


def test_profiles_cover_the_seven_formats_with_documented_assumptions() -> None:
    assert set(PROFILES) == {
        "23andme",
        "ancestry",
        "myheritage",
        "ftdna",
        "livingdna",
        "gedmatch",
        "vcf",
    }
    for profile in PROFILES.values():
        assert profile.orientation == "forward" and profile.notes
    assert PROFILES["vcf"].default_build is None
