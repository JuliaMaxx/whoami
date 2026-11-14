"""Reading a 23andMe file the way the product does: the verbatim v5 preamble (with
fictional rows), no-call rows, malformed rows and the single-call classifier."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Marker, TraitEntry
from backend.services.ingest import MAX_DIAGNOSTICS, call_status, observe, read_upload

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
    assert upload.diagnostics[0].startswith("Line 31: unsupported layout")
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
