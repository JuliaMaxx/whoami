"""The 23andMe traits fixture through the ingest: the real v5 preamble, the five
traits' markers on build 37, no-call and indel rows, and the per-marker checks."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import call_status, observe, read_upload

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "backend/tests/dna_samples/23andme/23andme_traits.txt"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
RS671 = "rs671\t12\t112241766\tAG"


@pytest.fixture
def rs671() -> Marker:
    entry = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    marker = entry.marker("rs671")
    assert marker is not None
    return marker


def fixture_lines() -> list[str]:
    return FIXTURE.read_text(encoding="utf-8").split("\n")


def with_rs671(row: str) -> list[str]:
    """The fixture with its rs671 row replaced."""
    lines = fixture_lines()
    lines[lines.index(RS671)] = row
    return lines


def test_fixture_reads_clean_as_a_build_37_forward_strand_file(rs671: Marker) -> None:
    upload = read_upload(fixture_lines())
    assert upload.provider == "23andme" and upload.provider_label == "23andMe"
    assert upload.genome_build == "GRCh37" and upload.orientation == "forward"
    assert upload.rows_read == 13 and upload.diagnostics == []
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh37"


def test_literal_calls_are_kept_per_row() -> None:
    upload = read_upload(fixture_lines())
    calls = {rsid: rows[0].genotype for rsid, rows in upload.rows.items()}
    assert calls["rs13328684"] == "--" and call_status(calls["rs13328684"]) == "no_call"
    assert (
        calls["rs4030303"] == "DI" and call_status(calls["rs4030303"]) == "unsupported"
    )
    assert calls["i3000001"] == "A" and call_status(calls["i3000001"]) == "unsupported"
    assert upload.rows["rs762551"][0].position == 75041917
    assert upload.rows["rs12913832"][0].chromosome == "15"


def test_a_no_call_row_is_a_no_call(rs671: Marker) -> None:
    upload = read_upload(with_rs671("rs671\t12\t112241766\t--"))
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "no_call"


def test_a_partial_call_is_partial(rs671: Marker) -> None:
    upload = read_upload(with_rs671("rs671\t12\t112241766\tA-"))
    assert observe(upload, rs671).status == "partial"


def test_a_conflicting_duplicate_is_conflicting(rs671: Marker) -> None:
    upload = read_upload(fixture_lines() + ["rs671\t12\t112241766\tGG"])
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "conflicting"


def test_a_build_38_position_under_the_build_37_header_is_a_mismatch(
    rs671: Marker,
) -> None:
    observation = observe(read_upload(with_rs671("rs671\t12\t111803962\tAG")), rs671)
    assert observation.status == "build_mismatch"
    assert "declares GRCh37" in observation.note


def test_a_position_on_neither_build_is_a_mismatch(rs671: Marker) -> None:
    observation = observe(read_upload(with_rs671("rs671\t12\t112241767\tAG")), rs671)
    assert observation.status == "build_mismatch"
    assert "does not match" in observation.note
