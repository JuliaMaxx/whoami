"""The AncestryDNA traits fixture through the HTTP routes: the provider is
reported and the reviewed alcohol flush wording is shown for an A/G call on
build 37."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import app

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "backend/tests/dna_samples/ancestry/ancestry_traits.txt"
HEADLINE = "You are likely to flush after drinking alcohol."


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as active:
        yield active


def post(client: TestClient, route: str) -> Any:
    return client.post(
        route,
        params={"catalog": "manual"},
        files={"file": (FIXTURE.name, FIXTURE.read_bytes(), "text/plain")},
    )


def test_analyze_reports_the_provider_and_the_one_copy_outcome(
    client: TestClient,
) -> None:
    response = post(client, "/analyze/")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["upload"]["provider"] == "ancestry"
    assert body["upload"]["provider_label"] == "AncestryDNA"
    assert body["upload"]["rows_read"] == 13 and body["upload"]["diagnostics"] == []
    card = next(t for t in body["traits"] if t["trait_id"] == "alcohol_flush")
    assert card["outcome"] == "one_copy" and card["tone"] == "likely"
    assert card["marker_statuses"] == [{"rsid": "rs671", "status": "found"}]
    assert card["markers_found"] == 1 and card["markers_total"] == 1


def test_evaluate_shows_the_reviewed_headline_on_build_37(client: TestClient) -> None:
    response = post(client, "/traits/alcohol_flush/evaluate")
    assert response.status_code == 200, response.text
    analysis = response.json()["analysis"]
    assert analysis["outcome"] == "one_copy"
    assert analysis["result_content"]["headline"] == HEADLINE
    assert analysis["markers"][0]["rsid"] == "rs671"
    assert analysis["markers"][0]["status"] == "found"
    assert analysis["markers"][0]["genotype"] == "AG"
    assert analysis["markers"][0]["genome_build"] == "GRCh37"
    assert analysis["upload"]["provider"] == "ancestry"
    assert analysis["upload"]["provider_label"] == "AncestryDNA"
