"""Curator routes on and off, the approval round trip through HTTP and the CLI,
and the visible demotion of an approved file edited on disk."""

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.models.trait import Review, TraitEntry
from backend.services import curator
from backend.services.catalog import CATALOG_ROOT
from backend.services.research import run as run_module
from backend.services.research.types import RunRecord

MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"


def load_manual() -> TraitEntry:
    return TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    root = tmp_path / "catalog"
    (root / "pipeline").mkdir(parents=True)
    (root / "manual").mkdir()
    shutil.copy(MANUAL, root / "manual" / "alcohol_flush.json")
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    draft = load_manual().model_copy(update={"review": Review()})
    curator.write_entry(drafts / "alcohol_flush.json", draft)
    monkeypatch.setenv("WHOAMI_CATALOG_ROOT", str(root))
    monkeypatch.setenv("WHOAMI_DRAFTS_DIR", str(drafts))
    return {"root": root, "drafts": drafts}


@pytest.fixture
def client(workspace: dict[str, Path]) -> Iterator[TestClient]:
    with TestClient(create_app(curator=True), raise_server_exceptions=False) as active:
        yield active


def test_curator_routes_are_off_without_the_flag(
    workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WHOAMI_CURATOR", raising=False)
    with TestClient(create_app()) as public:
        assert public.get("/curator/entries").status_code == 404
        assert public.get("/traits/", params={"catalog": "manual"}).status_code == 200
    monkeypatch.setenv("WHOAMI_CURATOR", "1")
    with TestClient(create_app()) as flagged:
        assert flagged.get("/curator/entries").status_code == 200


def test_list_detail_save_and_approve_round_trip(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    status = client.get("/curator/status").json()
    assert status["drafts"] == 1
    assert {c["name"]: c["approved"] for c in status["catalogs"]} == {
        "manual": 1,
        "pipeline": 0,
    }
    listing = client.get("/curator/entries").json()
    assert [(e["location"], e["state"]) for e in listing] == [
        ("drafts", "draft"),
        ("manual", "approved"),
    ]
    detail = client.get("/curator/entries/drafts/alcohol_flush")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["preview"]["id"] == "alcohol_flush"
    assert body["entry"]["review"]["status"] == "draft"
    assert all(check["level"] == "warning" for check in body["checks"]), body["checks"]
    assert len(body["content_sha256"]) == 64

    edited = body["entry"]
    edited["texts"]["description"] = "Edited by the curator page for this test."
    saved = client.put("/curator/entries/drafts/alcohol_flush", json={"entry": edited})
    assert saved.status_code == 200, saved.text
    assert saved.json()["summary"]["state"] == "draft"
    assert saved.json()["preview"]["description"].startswith("Edited by")

    assert client.get("/traits/alcohol_flush").status_code == 404, "pipeline empty"
    approved = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test", "catalog": "pipeline"},
    )
    assert approved.status_code == 200, approved.text
    result = approved.json()
    assert result["summary"]["state"] == "approved"
    assert result["summary"]["location"] == "pipeline"
    assert result["summary"]["reviewer"] == "Curator Test"
    assert len(result["approved_sha256"]) == 64
    assert (workspace["root"] / "pipeline" / "alcohol_flush.json").is_file()
    assert not (workspace["drafts"] / "alcohol_flush.json").exists(), "draft moved"
    served = client.get("/traits/alcohol_flush")
    assert served.status_code == 200, "served without a restart"
    assert served.json()["description"].startswith("Edited by")
    assert (
        client.get("/traits/alcohol_flush", params={"catalog": "manual"}).json()[
            "description"
        ]
        != served.json()["description"]
    ), "manual catalog untouched"


def test_editing_an_approved_file_on_disk_demotes_it_visibly(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    path = workspace["root"] / "manual" / "alcohol_flush.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["texts"]["description"] = "Changed in an editor after approval."
    path.write_text(json.dumps(data), encoding="utf-8")
    entries = {e["location"]: e for e in client.get("/curator/entries").json()}
    assert entries["manual"]["state"] == "edited"
    detail = client.get("/curator/entries/manual/alcohol_flush").json()
    assert detail["summary"]["state"] == "edited"
    with TestClient(create_app(curator=True)) as restarted:
        assert restarted.get("/traits/", params={"catalog": "manual"}).json() == []
        reapproved = restarted.post(
            "/curator/entries/manual/alcohol_flush/approve",
            json={"reviewer": "Curator Test", "catalog": "manual"},
        )
        assert reapproved.status_code == 200, reapproved.text
        assert [
            t["id"]
            for t in restarted.get("/traits/", params={"catalog": "manual"}).json()
        ] == ["alcohol_flush"]


def test_check_errors_block_approval_unless_forced(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    path = workspace["drafts"] / "alcohol_flush.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["interpretation"]["outcomes"]["one_copy"][
        "outcome_summary"
    ] = "About 70 percent of carriers flush."
    path.write_text(json.dumps(data), encoding="utf-8")
    refused = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test"},
    )
    assert refused.status_code == 409 and "number_in_outcome" not in refused.text
    assert "automatic checks" in refused.json()["detail"]
    forced = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test", "force": True},
    )
    assert forced.status_code == 200, forced.text
    assert client.get("/curator/entries/drafts/nope").status_code == 404
    assert client.get("/curator/entries/drafts/Bad-Id").status_code == 404


def test_saving_must_keep_the_trait_id_and_validate(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    entry = client.get("/curator/entries/drafts/alcohol_flush").json()["entry"]
    entry["id"] = "other"
    assert (
        client.put(
            "/curator/entries/drafts/alcohol_flush", json={"entry": entry}
        ).status_code
        == 404
    )
    entry["id"] = "alcohol_flush"
    entry["interpretation"]["rules"] = entry["interpretation"]["rules"][:1]
    assert (
        client.put(
            "/curator/entries/drafts/alcohol_flush", json={"entry": entry}
        ).status_code
        == 422
    )


def test_research_route_runs_the_pipeline_and_points_at_the_draft(
    client: TestClient, workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_research(trait: str, **kwargs: Any) -> RunRecord:
        from datetime import datetime, timezone

        target = kwargs["drafts_dir"] / "lactose_intolerance.json"
        draft = load_manual().model_copy(
            update={"id": "lactose_intolerance", "review": Review()}
        )
        curator.write_entry(target, draft)
        return RunRecord(
            run_id="lactose_intolerance-test",
            trait_id="lactose_intolerance",
            trait_name=trait,
            started_at=datetime.now(timezone.utc),
            drafter="template",
            draft_path=str(target),
        )

    import backend.routes.curator as curator_routes

    monkeypatch.setattr(curator_routes, "research", fake_research)
    response = client.post(
        "/curator/research",
        json={"trait": "Lactose digestion ability", "use_llm": False},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["run"]["drafter"] == "template"
    assert body["draft"]["trait_id"] == "lactose_intolerance"
    assert body["draft"]["location"] == "drafts"


def test_cli_lists_checks_and_approves(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert curator.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "drafts   draft    alcohol_flush" in out
    assert "manual   approved alcohol_flush" in out
    assert curator.main(["check", "drafts", "alcohol_flush"]) == 0
    assert "state=draft" in capsys.readouterr().out
    assert curator.main(["approve", "alcohol_flush", "--reviewer", "CLI Test"]) == 0
    assert "approved alcohol_flush ->" in capsys.readouterr().out
    approved = curator.read_entry(workspace["root"] / "pipeline" / "alcohol_flush.json")
    assert (
        approved.review.reviewer == "CLI Test"
        and curator.entry_state(approved) == "approved"
    )
    assert curator.main(["approve", "nope", "--reviewer", "x"]) == 1
    assert "error:" in capsys.readouterr().err
    assert run_module.DRAFTS_DIR.name == "drafts"
