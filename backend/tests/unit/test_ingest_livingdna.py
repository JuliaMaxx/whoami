"""Reading a Living DNA export the way the product does: the versioned preamble
that declares build 37, the commented header, then one marker at a time."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import observe, read_upload

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "backend/tests/dna_samples/livingdna/livingdna_traits.txt"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
RS671 = "rs671\t12\t112241766\tAG"


@pytest.fixture
def rs671() -> Marker:
    entry = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    marker = entry.marker("rs671")
    assert marker is not None
    return marker


def fixture_lines(rs671_row: str = RS671) -> list[str]:
    lines = FIXTURE.read_text(encoding="utf-8").split("\n")
    assert RS671 in lines
    return [rs671_row if line == RS671 else line for line in lines]


def test_fixture_reads_clean_and_declares_build_37(rs671: Marker) -> None:
    upload = read_upload(fixture_lines())
    assert upload.provider == "livingdna" and upload.provider_label == "Living DNA"
    assert upload.genome_build == "GRCh37" and upload.orientation == "forward"
    assert upload.diagnostics == [] and upload.rows_read == 9
    assert upload.invalid_rsids == frozenset(), "the commented header is no row"
    assert upload.rows["rs4477212"][0].genotype == "--", "no-call kept verbatim"
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh37"


@pytest.mark.parametrize(
    "call,status", [("--", "no_call"), ("", "no_call"), ("A-", "partial")]
)
def test_unusable_calls_are_classified_not_reported(
    rs671: Marker, call: str, status: str
) -> None:
    upload = read_upload(fixture_lines(RS671.replace("AG", call)))
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == status


def test_a_duplicate_with_another_call_is_conflicting(rs671: Marker) -> None:
    upload = read_upload(fixture_lines() + [RS671.replace("AG", "GG")])
    assert observe(upload, rs671).status == "conflicting"


def test_the_grch38_position_under_the_build_37_header_is_a_mismatch(
    rs671: Marker,
) -> None:
    upload = read_upload(fixture_lines(RS671.replace("112241766", "111803962")))
    observation = observe(upload, rs671)
    assert observation.status == "build_mismatch"
    assert "declares GRCh37" in observation.note


def test_a_position_on_neither_build_is_a_build_mismatch(rs671: Marker) -> None:
    upload = read_upload(fixture_lines(RS671.replace("112241766", "112241767")))
    observation = observe(upload, rs671)
    assert observation.status == "build_mismatch"
    assert "does not match this marker" in observation.note
