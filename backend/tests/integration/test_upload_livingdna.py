"""A Living DNA export through both public analysis routes."""

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import app

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "backend/tests/dna_samples/livingdna/livingdna_traits.txt"
HEADLINE = "You are likely to flush after drinking alcohol."


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as active:
        yield active


def post(client: TestClient, route: str) -> httpx.Response:
    return client.post(
        route,
        params={"catalog": "manual"},
        files={"file": (FIXTURE.name, FIXTURE.read_bytes(), "text/plain")},
    )


def test_analyze_names_the_provider_and_shows_the_outcome(client: TestClient) -> None:
    response = post(client, "/analyze/")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["upload"] == {
        "provider": "livingdna",
        "provider_label": "Living DNA",
        "rows_read": 9,
        "lines_skipped": 0,
        "diagnostics": [],
    }
    [card] = body["traits"]
    assert card["trait_id"] == "alcohol_flush" and card["outcome"] == "one_copy"
    assert card["marker_statuses"] == [{"rsid": "rs671", "status": "found"}]


def test_evaluate_shows_the_reviewed_headline_on_the_declared_build(
    client: TestClient,
) -> None:
    response = post(client, "/traits/alcohol_flush/evaluate")
    assert response.status_code == 200, response.text
    analysis = response.json()["analysis"]
    assert analysis["outcome"] == "one_copy"
    assert analysis["result_content"]["headline"] == HEADLINE
    [marker] = analysis["markers"]
    assert marker["rsid"] == "rs671" and marker["genotype"] == "AG"
    assert marker["genome_build"] == "GRCh37"
    assert analysis["upload"]["provider"] == "livingdna"
