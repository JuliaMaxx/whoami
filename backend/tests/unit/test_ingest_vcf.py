"""Reading a single-sample VCF the way the product does: the build from the
``##reference`` line or from the position alone, explicit missing calls, haploid
and indel rows kept raw, duplicates and wrong builds withheld."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import call_status, observe, read_upload

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "backend/tests/dna_samples/vcf"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
RS671_ROW = "12\t112241766\trs671\tG\tA\t50\tPASS\tDP=40\tGT:DP:GQ\t0/1:40:99"


@pytest.fixture
def rs671() -> Marker:
    entry = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    marker = entry.marker("rs671")
    assert marker is not None
    return marker


def fixture_lines(name: str = "vcf_traits.vcf") -> list[str]:
    return (SAMPLES / name).read_text(encoding="utf-8").split("\n")


def with_rs671(call: str, ref: str = "G", alt: str = "A") -> list[str]:
    """The build-37 fixture with the REF, ALT and GT of its rs671 row replaced."""
    lines = fixture_lines()
    row = RS671_ROW.replace("\tG\tA\t", f"\t{ref}\t{alt}\t")
    lines[lines.index(RS671_ROW)] = row.replace("0/1:40:99", f"{call}:40:99")
    return lines


def test_build_37_fixture_reads_clean_and_finds_rs671(rs671: Marker) -> None:
    upload = read_upload(fixture_lines())
    assert upload.provider == "vcf" and upload.provider_label == "VCF"
    assert upload.genome_build == "GRCh37", "from ##reference=...hs37d5"
    assert upload.orientation == "forward"
    assert upload.diagnostics == []
    assert upload.rows_read == 9 and upload.invalid_rsids == frozenset()
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh37"


def test_the_fixture_no_call_haploid_and_indel_rows_stay_raw() -> None:
    upload = read_upload(fixture_lines())
    raw = {rsid: rows[0].genotype for rsid, rows in upload.rows.items()}
    assert raw["rs99999901"] == ".." and call_status(raw["rs99999901"]) == "no_call"
    assert raw["rs99999902"] == "T"
    assert call_status(raw["rs99999902"]) == "unsupported", "haploid, never doubled"
    assert raw["rs99999903"] == "GAT/G"
    assert call_status(raw["rs99999903"]) == "unsupported"


@pytest.mark.parametrize(
    "call,status",
    [
        ("./.", "no_call"),
        (".|.", "no_call"),
        (".", "no_call"),
        ("0/.", "partial"),
        ("./1", "partial"),
        ("1", "unsupported"),  # haploid: not a diploid call
        ("0", "unsupported"),
    ],
)
def test_missing_and_haploid_calls_are_classified_not_guessed(
    rs671: Marker, call: str, status: str
) -> None:
    upload = read_upload(with_rs671(call))
    assert upload.diagnostics == [], "unreadable calls are not problems"
    assert observe(upload, rs671).status == status


@pytest.mark.parametrize(
    "ref,alt,call,raw",
    [
        ("GAT", "G", "0/1", "GAT/G"),
        ("G", "GA", "1/1", "GA/GA"),
        ("GAT", "G", "0/0", "GAT/GAT"),  # not read as GG
        ("G", "<DEL>", "0/1", "G/<DEL>"),
        ("G", "*", "1/1", "*/*"),
    ],
)
def test_an_indel_or_symbolic_row_is_unsupported_never_a_clean_call(
    rs671: Marker, ref: str, alt: str, call: str, raw: str
) -> None:
    upload = read_upload(with_rs671(call, ref, alt))
    assert upload.rows["rs671"][0].genotype == raw
    observation = observe(upload, rs671)
    assert observation.status == "unsupported"
    assert "not a diploid two-letter SNV genotype" in observation.note


def test_a_site_absent_from_the_file_is_missing_not_reference(rs671: Marker) -> None:
    lines = [line for line in fixture_lines() if line != RS671_ROW]
    assert observe(read_upload(lines), rs671).status == "missing"


def test_a_duplicate_with_a_different_call_is_conflicting(rs671: Marker) -> None:
    same = fixture_lines() + [RS671_ROW]
    assert observe(read_upload(same), rs671).status == "found"
    different = fixture_lines() + [RS671_ROW.replace("0/1:40:99", "1/1:38:99")]
    observation = observe(read_upload(different), rs671)
    assert observation.status == "conflicting"
    assert "more than once" in observation.note


@pytest.mark.parametrize(
    "position,wording",
    [(111803962, "declares GRCh37"), (112241767, "does not match")],
)
def test_a_build_37_file_with_rs671_off_its_grch37_position_is_withheld(
    rs671: Marker, position: int, wording: str
) -> None:
    lines = [
        line.replace("12\t112241766\trs671", f"12\t{position}\trs671")
        for line in fixture_lines()
    ]
    observation = observe(read_upload(lines), rs671)
    assert observation.status == "build_mismatch"
    assert wording in observation.note


def test_a_grch38_file_without_a_reference_line_is_recognized_by_position(
    rs671: Marker,
) -> None:
    upload = read_upload(fixture_lines("vcf_traits_grch38.vcf"))
    assert upload.provider == "vcf" and upload.genome_build is None
    assert upload.diagnostics == [] and upload.rows_read == 6
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh38"


def test_a_declared_build_that_disagrees_with_the_position_is_withheld(
    rs671: Marker,
) -> None:
    lines = [line.replace("hs37d5.fa", "GRCh38.p14.fa") for line in fixture_lines()]
    upload = read_upload(lines)
    assert upload.genome_build == "GRCh38"
    observation = observe(upload, rs671)
    assert observation.status == "build_mismatch"
    assert "declares GRCh38" in observation.note
