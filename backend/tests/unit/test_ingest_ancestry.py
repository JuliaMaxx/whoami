"""The AncestryDNA traits fixture through the ingest: the real preamble, the five
traits' markers in two allele columns, "0 0" no-calls, chromosomes 23 to 26 and
the per-marker checks."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import call_status, observe, read_upload

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "backend/tests/dna_samples/ancestry/ancestry_traits.txt"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
RS671 = "rs671\t12\t112241766\tA\tG"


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
    assert upload.provider == "ancestry" and upload.provider_label == "AncestryDNA"
    assert upload.genome_build == "GRCh37" and upload.orientation == "forward"
    assert upload.rows_read == 13 and upload.diagnostics == []
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh37"


def test_allele_columns_are_joined_and_chromosomes_23_to_26_are_named() -> None:
    upload = read_upload(fixture_lines())
    calls = {rsid: rows[0].genotype for rsid, rows in upload.rows.items()}
    assert calls["rs4040617"] == "00" and call_status(calls["rs4040617"]) == "no_call"
    assert calls["rs762551"] == "AC" and upload.rows["rs762551"][0].position == 75041917
    assert upload.rows["rs5939319"][0].chromosome == "X"
    assert upload.rows["rs2032658"][0].chromosome == "Y"
    assert upload.rows["rs28357382"][0].chromosome == "MT"


def test_a_split_no_call_row_is_a_no_call(rs671: Marker) -> None:
    upload = read_upload(with_rs671("rs671\t12\t112241766\t0\t0"))
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "no_call"


def test_one_missing_allele_is_partial(rs671: Marker) -> None:
    upload = read_upload(with_rs671("rs671\t12\t112241766\tA\t0"))
    assert observe(upload, rs671).status == "partial"


def test_a_conflicting_duplicate_is_conflicting(rs671: Marker) -> None:
    upload = read_upload(fixture_lines() + ["rs671\t12\t112241766\tG\tG"])
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "conflicting"


def test_a_build_38_position_under_the_build_37_preamble_is_a_mismatch(
    rs671: Marker,
) -> None:
    observation = observe(read_upload(with_rs671("rs671\t12\t111803962\tA\tG")), rs671)
    assert observation.status == "build_mismatch"
    assert "declares GRCh37" in observation.note


def test_a_position_on_neither_build_is_a_mismatch(rs671: Marker) -> None:
    observation = observe(read_upload(with_rs671("rs671\t12\t112241767\tA\tG")), rs671)
    assert observation.status == "build_mismatch"
    assert "does not match" in observation.note
