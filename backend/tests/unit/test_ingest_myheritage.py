"""The MyHeritage traits fixture through the ingest: the real preamble, quoted CSV
rows with the five traits' markers on build 37, "--" no-calls and the per-marker
checks."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import call_status, observe, read_upload

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "backend/tests/dna_samples/myheritage/myheritage_traits.csv"
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
RS671 = '"rs671","12","112241766","AG"'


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
    assert upload.provider == "myheritage" and upload.provider_label == "MyHeritage"
    assert upload.genome_build == "GRCh37" and upload.orientation == "forward"
    assert upload.rows_read == 12 and upload.diagnostics == []
    found = observe(upload, rs671)
    assert found.status == "found"
    assert found.genotype == "AG" and found.genome_build == "GRCh37"


def test_quotes_are_stripped_and_literal_calls_are_kept() -> None:
    upload = read_upload(fixture_lines())
    assert all('"' not in rsid for rsid in upload.rows)
    calls = {rsid: rows[0].genotype for rsid, rows in upload.rows.items()}
    assert calls["rs3131972"] == "--" and call_status(calls["rs3131972"]) == "no_call"
    assert (
        calls["rs2032658"] == "C" and call_status(calls["rs2032658"]) == "unsupported"
    )
    assert upload.rows["rs713598"][0].position == 141673345
    assert upload.rows["rs12913832"][0].chromosome == "15"


def test_a_no_call_row_is_a_no_call(rs671: Marker) -> None:
    upload = read_upload(with_rs671('"rs671","12","112241766","--"'))
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "no_call"


def test_a_partial_call_is_partial(rs671: Marker) -> None:
    upload = read_upload(with_rs671('"rs671","12","112241766","A-"'))
    assert observe(upload, rs671).status == "partial"


def test_a_conflicting_duplicate_is_conflicting(rs671: Marker) -> None:
    upload = read_upload(fixture_lines() + ['"rs671","12","112241766","GG"'])
    assert upload.diagnostics == []
    assert observe(upload, rs671).status == "conflicting"


def test_a_build_38_position_under_the_build_37_preamble_is_a_mismatch(
    rs671: Marker,
) -> None:
    lines = with_rs671('"rs671","12","111803962","AG"')
    observation = observe(read_upload(lines), rs671)
    assert observation.status == "build_mismatch"
    assert "declares GRCh37" in observation.note


def test_a_position_on_neither_build_is_a_mismatch(rs671: Marker) -> None:
    lines = with_rs671('"rs671","12","112241767","AG"')
    observation = observe(read_upload(lines), rs671)
    assert observation.status == "build_mismatch"
    assert "does not match" in observation.note
