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
    curator.write_entry(drafts / "alcohol_flush.json", pipeline_draft())
    runs = tmp_path / "runs"
    cache = tmp_path / "cache"
    monkeypatch.setenv("WHOAMI_CATALOG_ROOT", str(root))
    monkeypatch.setenv("WHOAMI_DRAFTS_DIR", str(drafts))
    monkeypatch.setenv("WHOAMI_RUNS_DIR", str(runs))
    monkeypatch.setenv("WHOAMI_REFSNP_CACHE", str(cache))
    return {"root": root, "drafts": drafts, "runs": runs, "cache": cache}


def pipeline_draft(trait_id: str = "alcohol_flush") -> TraitEntry:
    """The manual entry dressed as a pipeline draft (approvable into pipeline/)."""
    entry = load_manual()
    provenance = entry.provenance.model_copy(
        update={"method": "pipeline", "run_id": f"{trait_id}-test"}
    )
    return entry.model_copy(
        update={"id": trait_id, "provenance": provenance, "review": Review()}
    )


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
        == 422
    ), "a different id is a bad request, not a missing entry"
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


# --- approval targets and overwrites ---------------------------------------------


def test_approval_follows_the_entry_method_and_refuses_silent_overwrites(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    # A pipeline draft cannot be approved into the manual catalog.
    wrong = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test", "catalog": "manual"},
    )
    assert wrong.status_code == 422 and "pipeline entry" in wrong.json()["detail"]
    # A manual catalog entry cannot be copied into the pipeline catalog.
    copied = client.post(
        "/curator/entries/manual/alcohol_flush/approve",
        json={"reviewer": "Curator Test", "catalog": "pipeline"},
    )
    assert copied.status_code == 422
    assert not (workspace["root"] / "pipeline" / "alcohol_flush.json").exists()

    # Without a catalog the draft goes where its provenance says.
    first = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["summary"]["location"] == "pipeline"

    # A second draft of the same trait must not replace the approved file silently.
    curator.write_entry(workspace["drafts"] / "alcohol_flush.json", pipeline_draft())
    refused = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Second Curator"},
    )
    assert refused.status_code == 409 and "overwrite" in refused.json()["detail"]
    assert (workspace["drafts"] / "alcohol_flush.json").is_file(), "draft kept"
    replaced = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Second Curator", "overwrite": True},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["summary"]["reviewer"] == "Second Curator"

    # Re-approving a catalog entry in place needs no overwrite flag.
    in_place = client.post(
        "/curator/entries/manual/alcohol_flush/approve",
        json={"reviewer": "Curator Test"},
    )
    assert in_place.status_code == 200, in_place.text
    assert in_place.json()["summary"]["location"] == "manual"


def test_a_blank_reviewer_is_a_validation_error_not_a_crash(
    client: TestClient,
) -> None:
    response = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "   "},
    )
    assert response.status_code == 422, response.text
    with pytest.raises(curator.EntryInvalid):
        curator.approve_entry(
            curator.CuratorPaths.from_env(), "drafts", "alcohol_flush", "  "
        )


# --- saving catalog files ---------------------------------------------------------


def test_saving_a_catalog_entry_demotes_it_and_stops_serving_the_old_text(
    client: TestClient,
) -> None:
    before = client.get("/traits/alcohol_flush", params={"catalog": "manual"})
    assert before.status_code == 200
    detail = client.get("/curator/entries/manual/alcohol_flush").json()
    edited = detail["entry"]
    edited["texts"]["description"] = "Edited in the curator page, not approved yet."
    saved = client.put("/curator/entries/manual/alcohol_flush", json={"entry": edited})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["summary"]["state"] == "edited", "needs re-approval, not a draft"
    assert body["entry"]["review"]["status"] == "approved", "review block kept"
    assert (
        client.get("/traits/alcohol_flush", params={"catalog": "manual"}).status_code
        == 404
    ), "the in-memory catalog no longer serves the old approved text"
    again = client.post(
        "/curator/entries/manual/alcohol_flush/approve",
        json={"reviewer": "Curator Test"},
    )
    assert again.status_code == 200, again.text
    served = client.get("/traits/alcohol_flush", params={"catalog": "manual"})
    assert served.json()["description"].startswith("Edited in the curator page")


def test_saving_a_draft_ignores_a_review_block_sent_by_the_client(
    client: TestClient,
) -> None:
    entry = client.get("/curator/entries/drafts/alcohol_flush").json()["entry"]
    entry["review"] = client.get("/curator/entries/manual/alcohol_flush").json()[
        "entry"
    ]["review"]
    saved = client.put("/curator/entries/drafts/alcohol_flush", json={"entry": entry})
    assert saved.status_code == 200, saved.text
    assert saved.json()["summary"]["state"] == "draft"


# --- broken files -----------------------------------------------------------------


def test_a_broken_entry_file_is_listed_as_invalid_and_reads_as_422(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    (workspace["drafts"] / "broken_trait.json").write_text(
        '{"id": "broken_trait"', encoding="utf-8"
    )
    listing = {
        (e["location"], e["trait_id"]): e for e in client.get("/curator/entries").json()
    }
    broken = listing[("drafts", "broken_trait")]
    assert broken["state"] == "invalid"
    assert broken["error"] and "broken_trait.json" in broken["error"]
    assert broken["category"] is None and broken["method"] is None
    assert listing[("drafts", "alcohol_flush")]["error"] is None
    response = client.get("/curator/entries/drafts/broken_trait")
    assert response.status_code == 422
    assert "broken_trait.json" in response.json()["detail"]

    # Saving a valid entry over the broken file repairs it as a draft.
    entry = pipeline_draft("broken_trait").model_dump(mode="json")
    repaired = client.put("/curator/entries/drafts/broken_trait", json={"entry": entry})
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["summary"]["state"] == "draft"


# --- research route ---------------------------------------------------------------


def _fake_research(calls: list[dict[str, Any]], *, keep_existing: bool) -> Any:
    def fake(trait: str, **kwargs: Any) -> RunRecord:
        from datetime import datetime, timezone

        calls.append(kwargs)
        run_draft = kwargs["runs_dir"] / "alcohol_flush-test" / "draft.json"
        curator.write_entry(run_draft, pipeline_draft())
        target = kwargs["drafts_dir"] / "alcohol_flush.json"
        if not keep_existing:
            curator.write_entry(target, pipeline_draft())
        return RunRecord(
            run_id="alcohol_flush-test",
            trait_id="alcohol_flush",
            trait_name=trait,
            started_at=datetime.now(timezone.utc),
            drafter="template",
            draft_path=str(run_draft if keep_existing else target),
        )

    return fake


def test_research_keeps_an_existing_draft_and_says_so(
    client: TestClient, workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    import backend.routes.curator as curator_routes

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        curator_routes, "research", _fake_research(calls, keep_existing=True)
    )
    response = client.post(
        "/curator/research", json={"trait": "Alcohol flush", "use_llm": False}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["draft"] is None, "the old draft is not this run's draft"
    assert "kept" in body["message"] and "draft.json" in body["message"]
    # The configured folders reach the pipeline.
    assert calls[0]["runs_dir"] == workspace["runs"].resolve()
    assert calls[0]["cache_dir"] == workspace["cache"].resolve()
    assert calls[0]["drafts_dir"] == workspace["drafts"].resolve()

    monkeypatch.setattr(
        curator_routes, "research", _fake_research(calls, keep_existing=False)
    )
    written = client.post(
        "/curator/research",
        json={"trait": "Alcohol flush", "use_llm": False, "overwrite": True},
    ).json()
    assert written["draft"]["location"] == "drafts" and written["message"] is None


def test_research_run_id_collision_is_a_conflict(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import backend.routes.curator as curator_routes

    def colliding(trait: str, **kwargs: Any) -> RunRecord:
        raise FileExistsError("runs/alcohol_flush-20261115T000000Z")

    monkeypatch.setattr(curator_routes, "research", colliding)
    response = client.post(
        "/curator/research", json={"trait": "Alcohol flush", "use_llm": False}
    )
    assert response.status_code == 409


def test_curator_paths_read_the_runs_and_cache_folders_from_the_environment(
    workspace: dict[str, Path],
) -> None:
    paths = curator.CuratorPaths.from_env()
    assert paths.runs_dir == workspace["runs"].resolve()
    assert paths.cache_dir == workspace["cache"].resolve()


# --- CLI diff ----------------------------------------------------------------------


def test_cli_diff_compares_the_draft_or_the_run_first_pass_with_the_catalog(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    edited = pipeline_draft()
    edited.texts.description = "The curator rewrote this description."
    first_pass = pipeline_draft()
    run_draft = workspace["runs"] / "alcohol_flush-test" / "draft.json"
    curator.write_entry(run_draft, first_pass)
    curator.write_entry(workspace["drafts"] / "alcohol_flush.json", edited)

    # Draft present: draft versus the manual catalog entry.
    assert curator.main(["diff", "alcohol_flush", "--catalog", "manual"]) == 0
    out = capsys.readouterr().out
    assert "drafts" in out.splitlines()[0] and "text slots: 1 changed" in out
    assert "+ " in out and "The curator rewrote" in out

    # Approved and moved: the run's first pass versus the pipeline entry.
    assert curator.main(["approve", "alcohol_flush", "--reviewer", "CLI Test"]) == 0
    capsys.readouterr()
    assert curator.main(["diff", "alcohol_flush"]) == 0
    out = capsys.readouterr().out
    assert "draft.json" in out.splitlines()[0]
    assert "text slots: 1 changed" in out and "- " in out

    assert curator.main(["diff", "nope"]) == 1
    assert "no catalog entry" in capsys.readouterr().err


def test_running_the_module_does_not_warn_about_a_double_import(
    workspace: dict[str, Path],
) -> None:
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-B", "-W", "error::RuntimeWarning", "-m"]
        + ["backend.services.curator", "list"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[3],
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "RuntimeWarning" not in result.stderr
