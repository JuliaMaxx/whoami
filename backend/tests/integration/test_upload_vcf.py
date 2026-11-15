"""The two VCF fixtures through the real multipart routes against the manual
catalog: the build-37 file (``##reference``) and the build-38 file (recognized
by position) both show the reviewed one-copy outcome; multi-sample files get a
415 before anything is parsed."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.models.trait import TraitEntry
from backend.services.catalog import CATALOG_ROOT

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "backend/tests/dna_samples/vcf"
MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"
HEADLINE = "You are likely to flush after drinking alcohol."
MULTI_SAMPLE = (
    "##fileformat=VCFv4.2\n"
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1\tS2\n"
    "12\t112241766\trs671\tG\tA\t.\tPASS\t.\tGT\t0/1\t0/0\n"
).encode()


def post(client: TestClient, route: str, data: bytes) -> Any:
    return client.post(
        route,
        params={"catalog": "manual"},
        files={"file": ("sample.vcf", data, "text/plain")},
    )


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as active:
        yield active


@pytest.fixture
def entry() -> TraitEntry:
    return TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    "fixture,build,rows_read",
    [("vcf_traits.vcf", "GRCh37", 9), ("vcf_traits_grch38.vcf", "GRCh38", 6)],
)
def test_vcf_uploads_show_the_reviewed_one_copy_outcome(
    client: TestClient, entry: TraitEntry, fixture: str, build: str, rows_read: int
) -> None:
    data = (SAMPLES / fixture).read_bytes()
    bulk = post(client, "/analyze/", data)
    assert bulk.status_code == 200, bulk.text
    body = bulk.json()
    assert body["upload"] == {
        "provider": "vcf",
        "provider_label": "VCF",
        "rows_read": rows_read,
        "lines_skipped": 0,
        "diagnostics": [],
    }
    [card] = body["traits"]
    assert card["trait_id"] == "alcohol_flush" and card["outcome"] == "one_copy"
    assert card["marker_statuses"] == [{"rsid": "rs671", "status": "found"}]
    single = post(client, "/traits/alcohol_flush/evaluate", data)
    assert single.status_code == 200, single.text
    analysis = single.json()["analysis"]
    assert analysis["outcome"] == "one_copy"
    assert analysis["result_content"]["headline"] == HEADLINE
    assert entry.interpretation.outcomes["one_copy"].headline == HEADLINE
    assert analysis["markers"][0]["rsid"] == "rs671"
    assert analysis["markers"][0]["genotype"] == "AG"
    assert analysis["markers"][0]["genome_build"] == build


def test_an_explicit_no_call_shows_the_unavailable_wording(
    client: TestClient, entry: TraitEntry
) -> None:
    data = (SAMPLES / "vcf_traits.vcf").read_bytes()
    no_call = data.replace(b"\t0/1:40:99\n", b"\t./.:40:99\n")
    assert no_call != data
    [card] = post(client, "/analyze/", no_call).json()["traits"]
    assert card["outcome"] == "unavailable"
    assert card["marker_statuses"] == [{"rsid": "rs671", "status": "no_call"}]
    analysis = post(client, "/traits/alcohol_flush/evaluate", no_call).json()[
        "analysis"
    ]
    assert analysis["unavailable_reason"] == "no_call"
    unavailable = entry.interpretation.outcomes["unavailable"]
    assert analysis["result_content"]["headline"] == unavailable.headline


def test_a_multi_sample_vcf_is_refused_with_415(client: TestClient) -> None:
    for route in ("/analyze/", "/traits/alcohol_flush/evaluate"):
        response = post(client, route, MULTI_SAMPLE)
        assert response.status_code == 415, response.text
        assert "multi-sample" in response.json()["detail"]
