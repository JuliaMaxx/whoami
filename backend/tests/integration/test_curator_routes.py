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
from backend.services.research.types import LLMExchange, RunRecord

MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "research"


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
    first_pass = tmp_path / "first-pass"
    monkeypatch.setenv("WHOAMI_FIRST_PASS_DIR", str(first_pass))
    return {
        "root": root,
        "drafts": drafts,
        "runs": runs,
        "cache": cache,
        "first_pass": first_pass,
    }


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


def opened(client: TestClient, location: str, trait_id: str) -> str:
    """The content_sha256 the curator page shows for the entry right now."""
    detail = client.get(f"/curator/entries/{location}/{trait_id}")
    assert detail.status_code == 200, detail.text
    return str(detail.json()["content_sha256"])


def approval(
    client: TestClient, location: str, trait_id: str, **fields: Any
) -> dict[str, Any]:
    """An approve body for the version on disk now, as the page would send it."""
    return {"expected_sha256": opened(client, location, trait_id), **fields}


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
    saved = client.put(
        "/curator/entries/drafts/alcohol_flush",
        json={"entry": edited, "expected_sha256": body["content_sha256"]},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["summary"]["state"] == "draft"
    assert saved.json()["preview"]["description"].startswith("Edited by")

    assert client.get("/traits/alcohol_flush").status_code == 404, "pipeline empty"
    approved = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={
            "reviewer": "Curator Test",
            "catalog": "pipeline",
            "expected_sha256": saved.json()["content_sha256"],
        },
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
            json={
                "reviewer": "Curator Test",
                "catalog": "manual",
                "expected_sha256": detail["content_sha256"],
            },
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
        json=approval(client, "drafts", "alcohol_flush", reviewer="Curator Test"),
    )
    assert refused.status_code == 409 and "number_in_outcome" not in refused.text
    assert "automatic checks" in refused.json()["detail"]
    forced = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json=approval(
            client, "drafts", "alcohol_flush", reviewer="Curator Test", force=True
        ),
    )
    assert forced.status_code == 200, forced.text
    assert client.get("/curator/entries/drafts/nope").status_code == 404
    assert client.get("/curator/entries/drafts/Bad-Id").status_code == 404


def test_saving_must_keep_the_trait_id_and_validate(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    detail = client.get("/curator/entries/drafts/alcohol_flush").json()
    entry, sha = detail["entry"], detail["content_sha256"]
    entry["id"] = "other"
    other_id = client.put(
        "/curator/entries/drafts/alcohol_flush",
        json={"entry": entry, "expected_sha256": sha},
    )
    assert other_id.status_code == 422, "a different id is a bad request"
    assert "must match" in other_id.json()["detail"]
    entry["id"] = "alcohol_flush"
    entry["interpretation"]["rules"] = entry["interpretation"]["rules"][:1]
    assert (
        client.put(
            "/curator/entries/drafts/alcohol_flush",
            json={"entry": entry, "expected_sha256": sha},
        ).status_code
        == 422
    )


def test_research_route_runs_the_pipeline_and_points_at_the_draft(
    client: TestClient, workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_research(trait: str, **kwargs: Any) -> RunRecord:
        from datetime import datetime, timezone

        target = kwargs["drafts_dir"] / "pipeline" / "lactose_intolerance.json"
        draft = pipeline_draft("lactose_intolerance")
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


def test_discover_suggests_and_saves_nothing_then_the_ticked_items_are_saved(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timezone

    import backend.routes.curator as curator_routes

    seeds = tmp_path / "seeds.json"
    seeds.write_text(
        json.dumps(
            {
                "version": 1,
                "traits": [
                    {
                        "trait_id": "alcohol_flush",
                        "name": "Alcohol Flush Reaction",
                        "category": "health",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("WHOAMI_SEEDS_PATH", str(seeds))
    before = seeds.read_text(encoding="utf-8")
    calls: list[dict[str, Any]] = []

    def fake_research(trait: str, **kwargs: Any) -> RunRecord:
        calls.append(kwargs)
        return RunRecord.model_validate(
            {
                "run_id": "eye_colour-test",
                "trait_id": "eye_colour",
                "trait_name": trait,
                "started_at": datetime.now(timezone.utc),
                "suggestions": [
                    {"kind": "marker", "value": "rs12913832", "papers": 2},
                    {"kind": "phenotype_term", "value": "blue eye colour"},
                ],
            }
        )

    monkeypatch.setattr(curator_routes, "research", fake_research)
    form = {"trait_id": "eye_colour", "name": "Eye Colour", "category": "appearance"}
    found = client.post("/curator/discover", json={"seed": form})
    assert found.status_code == 200, found.text
    assert [s["value"] for s in found.json()["run"]["suggestions"]] == [
        "rs12913832",
        "blue eye colour",
    ]
    assert calls[0]["discover"] is True and calls[0]["seed"].name == "Eye Colour"
    assert seeds.read_text(encoding="utf-8") == before, "discovery saves nothing"
    assert client.get("/curator/seeds/eye_colour").status_code == 404

    ticked = [found.json()["run"]["suggestions"][0]]
    saved = client.put(
        "/curator/seeds/eye_colour", json={"seed": form, "accepted": ticked}
    )
    assert saved.status_code == 200, saved.text
    seed = client.get("/curator/seeds/eye_colour").json()
    assert (
        seed["rsids"] == ["rs12913832"]
        and "phenotype_terms" not in seed
        or (seed["phenotype_terms"] == [])
    )
    assert any(
        s["trait_id"] == "alcohol_flush" for s in client.get("/curator/seeds").json()
    )
    mismatch = client.put("/curator/seeds/other", json={"seed": form})
    assert mismatch.status_code == 422


def test_refsnp_route_lists_the_letters_and_warns_on_a_palindromic_site(
    client: TestClient, workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The seed form looks a marker up in dbSNP (a fake fetch here) and offers
    its letters; a C/G pair says to check the allele against dbSNP."""
    import backend.routes.curator as curator_routes
    from backend.services.research.run import CACHE_DIR

    asked: list[str] = []

    def fake_fetch(url: str) -> tuple[int, bytes]:
        asked.append(url)
        number = url.rstrip("/").rsplit("/", 1)[-1]
        path = CACHE_DIR / f"rs{number}.json"
        return (200, path.read_bytes()) if path.is_file() else (404, b"{}")

    monkeypatch.setattr(curator_routes, "refsnp_fetch", fake_fetch)
    bitter = client.get("/curator/refsnp/rs713598")
    assert bitter.status_code == 200, bitter.text
    data = bitter.json()
    assert (data["gene"], data["reference_allele"]) == ("TAS2R38", "C")
    assert data["alleles"][:2] == ["C", "G"]
    by_letter = {choice["allele"]: choice for choice in data["choices"]}
    assert by_letter["G"]["pair"] == ["C", "G"]
    assert "check this allele against dbSNP" in by_letter["G"]["warning"]
    assert (workspace["cache"] / "rs713598.json").is_file(), "cached like a run's"
    caffeine = client.get("/curator/refsnp/rs762551").json()
    by_letter = {choice["allele"]: choice for choice in caffeine["choices"]}
    assert by_letter["A"] == {
        "allele": "A",
        "pair": ["C", "A"],
        "genotypes": ["CC", "AC", "AA"],
        "warning": None,
    }
    # rs4988235 is G/A/T/C in dbSNP; T and C would only be complements of
    # the studied G/A pair, so they are not offered.
    lactose = client.get("/curator/refsnp/rs4988235").json()
    assert [c["allele"] for c in lactose["choices"]] == ["G", "A"]
    asked.clear()
    assert client.get("/curator/refsnp/rs713598").status_code == 200
    assert asked == [], "a cached record needs no request"
    assert client.get("/curator/refsnp/rs999999999999").status_code == 404
    assert client.get("/curator/refsnp/nonsense").status_code == 404
    monkeypatch.setattr(curator_routes, "refsnp_fetch", lambda url: (503, b""))
    busy = client.get("/curator/refsnp/rs1801133")
    assert busy.status_code == 502 and "busy or down" in busy.text


def test_cli_lists_checks_and_approves(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert curator.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "drafts   draft    alcohol_flush" in out
    assert "manual   approved alcohol_flush" in out
    assert curator.main(["check", "drafts", "alcohol_flush"]) == 0
    assert "state=draft" in capsys.readouterr().out
    assert (
        curator.main(
            [
                "approve",
                "alcohol_flush",
                "--reviewer",
                "CLI Test",
                "--method",
                "pipeline",
            ]
        )
        == 0
    )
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
        json=approval(
            client, "drafts", "alcohol_flush", reviewer="Curator Test", catalog="manual"
        ),
    )
    assert wrong.status_code == 422 and "pipeline entry" in wrong.json()["detail"]
    # A manual catalog entry cannot be copied into the pipeline catalog.
    copied = client.post(
        "/curator/entries/manual/alcohol_flush/approve",
        json=approval(
            client,
            "manual",
            "alcohol_flush",
            reviewer="Curator Test",
            catalog="pipeline",
        ),
    )
    assert copied.status_code == 422
    assert not (workspace["root"] / "pipeline" / "alcohol_flush.json").exists()

    # Without a catalog the draft goes where its provenance says.
    first = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json=approval(client, "drafts", "alcohol_flush", reviewer="Curator Test"),
    )
    assert first.status_code == 200, first.text
    assert first.json()["summary"]["location"] == "pipeline"

    # A second draft of the same trait must not replace the approved file silently.
    curator.write_entry(workspace["drafts"] / "alcohol_flush.json", pipeline_draft())
    refused = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json=approval(client, "drafts", "alcohol_flush", reviewer="Second Curator"),
    )
    assert refused.status_code == 409 and "overwrite" in refused.json()["detail"]
    assert (workspace["drafts"] / "alcohol_flush.json").is_file(), "draft kept"
    replaced = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json=approval(
            client, "drafts", "alcohol_flush", reviewer="Second Curator", overwrite=True
        ),
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["summary"]["reviewer"] == "Second Curator"

    # Re-approving a catalog entry in place needs no overwrite flag.
    in_place = client.post(
        "/curator/entries/manual/alcohol_flush/approve",
        json=approval(client, "manual", "alcohol_flush", reviewer="Curator Test"),
    )
    assert in_place.status_code == 200, in_place.text
    assert in_place.json()["summary"]["location"] == "manual"


def test_a_blank_reviewer_is_a_validation_error_not_a_crash(
    client: TestClient,
) -> None:
    response = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json=approval(client, "drafts", "alcohol_flush", reviewer="   "),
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
    saved = client.put(
        "/curator/entries/manual/alcohol_flush",
        json={"entry": edited, "expected_sha256": detail["content_sha256"]},
    )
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
        json={"reviewer": "Curator Test", "expected_sha256": body["content_sha256"]},
    )
    assert again.status_code == 200, again.text
    served = client.get("/traits/alcohol_flush", params={"catalog": "manual"})
    assert served.json()["description"].startswith("Edited in the curator page")


def test_saving_a_draft_ignores_a_review_block_sent_by_the_client(
    client: TestClient,
) -> None:
    detail = client.get("/curator/entries/drafts/alcohol_flush").json()
    entry = detail["entry"]
    entry["review"] = client.get("/curator/entries/manual/alcohol_flush").json()[
        "entry"
    ]["review"]
    saved = client.put(
        "/curator/entries/drafts/alcohol_flush",
        json={"entry": entry, "expected_sha256": detail["content_sha256"]},
    )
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

    # Saving a valid entry over the broken file repairs it as a draft; a file
    # that does not parse has no content hash to compare with.
    entry = pipeline_draft("broken_trait").model_dump(mode="json")
    repaired = client.put(
        "/curator/entries/drafts/broken_trait",
        json={"entry": entry, "expected_sha256": "0" * 64},
    )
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

    # A manual draft is compared with the manual catalog counterpart.
    manual = manual_draft("alcohol_flush")
    manual.texts.description = edited.texts.description
    curator.write_entry(workspace["drafts"] / "manual" / "alcohol_flush.json", manual)
    assert curator.main(["diff", "alcohol_flush", "--catalog", "manual"]) == 0
    out = capsys.readouterr().out
    assert "drafts" in out.splitlines()[0] and "text slots: 1 changed" in out
    assert "+ " in out and "The curator rewrote" in out

    # Approved and moved: the run's first pass versus the pipeline entry.
    assert (
        curator.main(
            [
                "approve",
                "alcohol_flush",
                "--reviewer",
                "CLI Test",
                "--method",
                "pipeline",
            ]
        )
        == 0
    )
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


# --- the version the curator saw ---------------------------------------------------


def _edit_on_disk(path: Path, summary: str) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["texts"]["simple_summary"] = summary
    path.write_text(json.dumps(data), encoding="utf-8")


def test_approval_refuses_a_file_changed_on_disk_after_it_was_opened(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    seen = opened(client, "drafts", "alcohol_flush")
    path = workspace["drafts"] / "alcohol_flush.json"
    _edit_on_disk(path, "Edited on disk after the curator opened the page.")
    refused = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test", "expected_sha256": seen},
    )
    assert refused.status_code == 409, refused.text
    assert "changed on disk since you opened it" in refused.json()["detail"]
    assert "reload" in refused.json()["detail"]
    assert path.is_file(), "the draft stays where it was"
    assert not (workspace["root"] / "pipeline" / "alcohol_flush.json").exists()
    assert client.get("/traits/alcohol_flush").status_code == 404

    # Without the hash the request is incomplete, not an approval of the file.
    missing = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test"},
    )
    assert missing.status_code == 422

    # After a reload the curator approves the version now on disk.
    reloaded = opened(client, "drafts", "alcohol_flush")
    assert reloaded != seen
    approved = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={"reviewer": "Curator Test", "expected_sha256": reloaded},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved_sha256"] == reloaded
    assert (
        client.get("/traits/alcohol_flush")
        .json()["simple_summary"]
        .startswith("Edited on disk")
    )


def test_saving_refuses_to_overwrite_a_file_changed_on_disk(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    detail = client.get("/curator/entries/manual/alcohol_flush").json()
    path = workspace["root"] / "manual" / "alcohol_flush.json"
    _edit_on_disk(path, "Someone else's edit in a text editor.")
    edited = detail["entry"]
    edited["texts"]["description"] = "The curator's edit of the old version."
    refused = client.put(
        "/curator/entries/manual/alcohol_flush",
        json={"entry": edited, "expected_sha256": detail["content_sha256"]},
    )
    assert refused.status_code == 409, refused.text
    assert "changed on disk since you opened it" in refused.json()["detail"]
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["texts"]["simple_summary"] == "Someone else's edit in a text editor."
    assert on_disk["texts"]["description"] != edited["texts"]["description"]


def test_cli_approve_checks_an_optional_expected_hash(
    workspace: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    paths = curator.CuratorPaths.from_env()
    seen = curator.get_entry(paths, "drafts", "alcohol_flush").content_sha256
    _edit_on_disk(workspace["drafts"] / "alcohol_flush.json", "Changed after check.")
    command = ["approve", "alcohol_flush", "--reviewer", "CLI Test"]
    assert curator.main([*command, "--expected-sha256", seen]) == 1
    assert "changed on disk" in capsys.readouterr().err
    current = curator.get_entry(paths, "drafts", "alcohol_flush").content_sha256
    assert curator.main([*command, "--expected-sha256", current]) == 0
    assert "approved alcohol_flush ->" in capsys.readouterr().out


# --- RefSNP records from the run folder ----------------------------------------------


def test_checks_read_the_run_folder_refsnp_copy_when_the_cache_lacks_it(
    workspace: dict[str, Path],
) -> None:
    paths = curator.CuratorPaths.from_env()
    draft = curator.read_entry(workspace["drafts"] / "alcohol_flush.json")
    assert draft.provenance.run_id == "alcohol_flush-test"

    def unresolved() -> list[str]:
        checks = curator.get_entry(paths, "drafts", "alcohol_flush").checks
        return [c.level for c in checks if c.name == "marker_unresolved"]

    assert unresolved() == ["warning"], "nothing cached, nothing saved by the run"

    responses = workspace["runs"] / "alcohol_flush-test" / "responses"
    responses.mkdir(parents=True)
    shutil.copy(FIXTURES / "refsnp-rs671.json", responses / "refsnp-rs671.json")
    assert unresolved() == [], "resolved from the run folder copy"
    assert not workspace["cache"].exists(), "the shared cache is left alone"

    # A run copy whose alleles disagree with the entry is an error, not a
    # warning that something might be missing.
    entry = draft.model_copy(deep=True)
    entry.markers[0].alleles = ["C", "T"]
    errors = {
        c.name
        for c in curator.checks_for(entry, paths)
        if c.level == "error" and c.name != "marker_unresolved"
    }
    assert "allele_orientation" in errors

    # A run id that is not a plain folder name is never followed.
    escaped = draft.model_copy(
        update={"provenance": draft.provenance.model_copy(update={"run_id": "../runs"})}
    )
    assert curator.run_folder(escaped, paths.runs_dir) is None


# -- models and saved runs ----------------------------------------------------


@pytest.fixture
def models_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two local profiles on a closed port."""
    path = tmp_path / "models.json"
    path.write_text(
        json.dumps(
            {
                "default": "local",
                "models": [
                    {
                        "id": "local",
                        "label": "Local test model",
                        "provider": "ollama",
                        "base_url": "http://127.0.0.1:1",
                        "model": "qwen2.5:7b",
                    },
                    {
                        "id": "local2",
                        "label": "Second local test model",
                        "provider": "ollama",
                        "base_url": "http://127.0.0.1:1",
                        "model": "qwen2.5:14b",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("WHOAMI_MODELS_PATH", str(path))
    return path


def saved_run(
    runs: Path, run_id: str, model: str, seconds: float, trait_id: str = "alcohol_flush"
) -> Path:
    """A finished model run of alcohol_flush with its draft."""
    from datetime import datetime, timezone

    folder = runs / run_id
    folder.mkdir(parents=True)
    record = RunRecord.model_validate(
        {
            "run_id": run_id,
            "trait_id": trait_id,
            "trait_name": "Alcohol Flush Reaction",
            "started_at": datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc),
            "completed_at": datetime(2026, 11, 19, 10, 5, tzinfo=timezone.utc),
            "seconds": seconds + 5,
            "drafter": "llm",
            "llm": {"base_url": "http://127.0.0.1:11434", "model": model},
            "steps": [{"name": "draft_llm", "status": "ok", "seconds": seconds}],
            "tally": {"slots_model": 30, "slots_template": 1},
        }
    )
    (folder / "run.json").write_text(record.model_dump_json(), encoding="utf-8")
    draft = pipeline_draft(trait_id).model_copy(
        update={"keywords": ["from the run", "alcohol flush"]}
    )
    curator.write_entry(folder / "draft.json", draft)
    return folder


def test_models_say_which_can_be_used_and_why_not(
    client: TestClient, workspace: dict[str, Path], models_file: Path
) -> None:
    saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "qwen2.5:7b", 90)
    response = client.get("/curator/models")
    assert response.status_code == 200, response.text
    local, second = response.json()
    assert local["id"] == "local" and local["default"] is True
    assert local["available"] is False and local["problem"]
    assert local["runs"] == 1 and local["median_seconds"] == 90
    assert second["available"] is False and second["problem"]


def test_research_refuses_an_unknown_model(
    client: TestClient, models_file: Path
) -> None:
    unknown = client.post("/curator/research", json={"trait": "x", "model_id": "nope"})
    assert unknown.status_code == 422 and "unknown model" in unknown.text


def test_runs_are_listed_read_and_a_run_draft_can_be_used(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    run_id = "alcohol_flush-20261119T100000Z"
    saved_run(workspace["runs"], run_id, "qwen2.5:14b", 300)
    runs = client.get("/curator/runs", params={"trait_id": "alcohol_flush"})
    assert runs.status_code == 200, runs.text
    [summary] = runs.json()
    assert summary["model"] == "qwen2.5:14b" and summary["has_draft"] is True
    assert summary["sections"] > 0 and summary["template_slots"] == 1
    draft = client.get(f"/curator/runs/{run_id}/draft")
    assert draft.json()["keywords"][0] == "from the run"
    used = client.post(f"/curator/runs/{run_id}/use")
    assert used.status_code == 200, used.text
    saved = curator.read_entry(workspace["drafts"] / "alcohol_flush.json")
    assert saved.keywords[0] == "from the run"
    assert client.get("/curator/runs/../draft").status_code == 404
    assert client.post("/curator/runs/nope-1/use").status_code == 404


def test_redraft_drafts_a_saved_run_again_with_the_chosen_model(
    client: TestClient,
    workspace: dict[str, Path],
    models_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import backend.routes.curator as curator_routes

    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "a", 1)
    seen: dict[str, Any] = {}

    def fake_resume(run_dir: Path, **kwargs: Any) -> RunRecord:
        seen.update(run_dir=run_dir, **kwargs)
        return read_record(run_dir)

    def read_record(run_dir: Path) -> RunRecord:
        return RunRecord.model_validate_json((run_dir / "run.json").read_text("utf-8"))

    monkeypatch.setattr(curator_routes, "resume", fake_resume)
    response = client.post(
        "/curator/runs/alcohol_flush-20261119T100000Z/redraft",
        json={"model_id": "local"},
    )
    assert response.status_code == 200, response.text
    assert seen["run_dir"] == folder
    assert seen["llm"].config.model == "qwen2.5:7b"
    assert seen["overwrite"] is False, "the trait's draft is kept"


def test_one_local_draft_at_a_time_and_a_running_run_is_listed_so(
    client: TestClient,
    workspace: dict[str, Path],
    models_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """While a local model drafts in this API, no other local draft or
    redraft starts (Ollama would queue it, and the wait would count as
    drafting time). A run.json without ``completed_at``
    is a run still going here (listed so) or one stopped (Redraft resumes
    it)."""
    import backend.routes.curator as curator_routes
    from backend.services.research import run as run_module

    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "a", 1)
    record = RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))
    unfinished = record.model_copy(update={"completed_at": None})
    (folder / "run.json").write_text(unfinished.model_dump_json(), encoding="utf-8")
    other = saved_run(workspace["runs"], "alcohol_flush-20261119T090000Z", "b", 1)
    running = run_module.ActiveRun(
        run_id=record.run_id,
        kind="research",
        trait_id=record.trait_id,
        trait_name=record.trait_name,
        started_at=record.started_at,
        record=unfinished,
    )
    monkeypatch.setattr(run_module, "RUNNING", {record.run_id: running})
    monkeypatch.setattr("backend.services.curator.RUNNING", run_module.RUNNING)
    monkeypatch.setattr("backend.routes.curator.RUNNING", run_module.RUNNING)
    listed = client.get("/curator/runs", params={"trait_id": "alcohol_flush"}).json()
    assert {r["run_id"]: r["drafting"] for r in listed} == {
        record.run_id: True,
        other.name: False,
    }

    held: list[bool] = []

    def fake_resume(run_dir: Path, **kwargs: Any) -> RunRecord:
        held.append(run_module.local_model_busy())  # the route holds the slot
        return RunRecord.model_validate_json((run_dir / "run.json").read_text("utf-8"))

    monkeypatch.setattr(curator_routes, "resume", fake_resume)
    redraft = f"/curator/runs/{other.name}/redraft"
    slot = run_module._LOCAL_MODEL
    assert slot.acquire(blocking=False), "a local draft is running"
    try:
        response = client.post(redraft, json={"model_id": "local"})
        assert response.status_code == 409 and "one local draft" in response.text
        response = client.post(
            "/curator/research",
            json={
                "trait": "Alcohol Flush Reaction",
                "use_llm": True,
                "model_id": "local",
            },
        )
        assert response.status_code == 409, "a new research run waits too"
        response = client.post(redraft, json={"model_id": "local2"})
        assert response.status_code == 409, "every local model uses the same slot"
    finally:
        slot.release()
    response = client.post(redraft, json={"model_id": "local"})
    assert response.status_code == 200 and not run_module.local_model_busy()
    assert len(held) == 1 and held[-1], "the local redraft held the slot as it ran"
    response = client.post(redraft, json={"model_id": "local2"})
    assert (
        response.status_code == 200 and held[-1] is True
    ), "every model holds the slot"

    def fake_research(trait: str, **kwargs: Any) -> RunRecord:
        held.append(run_module.local_model_busy())
        return RunRecord.model_validate_json((other / "run.json").read_text("utf-8"))

    monkeypatch.setattr(curator_routes, "research", fake_research)
    response = client.post(
        "/curator/research",
        json={"trait": "Alcohol Flush Reaction", "use_llm": True, "model_id": "local"},
    )
    assert response.status_code == 200 and held[-1] is True, "research holds it too"
    response = client.post(
        f"/curator/runs/{record.run_id}/redraft", json={"model_id": "local2"}
    )
    assert response.status_code == 409 and "still running" in response.text
    run_module.RUNNING.clear()  # the API restarted: the run was stopped
    listed = client.get("/curator/runs", params={"trait_id": "alcohol_flush"}).json()
    # Stopped without finishing: no longer listed.
    assert record.run_id not in {r["run_id"] for r in listed}


def test_a_run_with_an_unreadable_run_json_is_not_redrafted(
    client: TestClient, workspace: dict[str, Path], models_file: Path
) -> None:
    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "a", 1)
    (folder / "run.json").write_text("{ half a file", encoding="utf-8")
    response = client.post(
        "/curator/runs/alcohol_flush-20261119T100000Z/redraft",
        json={"model_id": "local"},
    )
    assert response.status_code == 422 and "unreadable" in response.text


def test_runs_refuse_a_trait_id_that_is_not_plain(client: TestClient) -> None:
    for bad in ("../x", "**", "Alcohol"):
        response = client.get("/curator/runs", params={"trait_id": bad})
        assert response.status_code == 404, bad


def test_a_run_whose_model_failed_is_listed_as_a_template_draft(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "m", 5)
    record = RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))
    fell_back = record.model_copy(update={"drafter": "template"})
    (folder / "run.json").write_text(fell_back.model_dump_json(), encoding="utf-8")
    [summary] = client.get("/curator/runs", params={"trait_id": "alcohol_flush"}).json()
    assert summary["model"] is None and summary["drafter"] == "template"


def test_a_cached_redraft_is_not_counted_as_drafting_time(
    workspace: dict[str, Path],
) -> None:
    saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "m", 80)
    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T110000Z", "m", 0.1)
    record = RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))
    assert record.llm is not None
    cached = record.llm.model_copy(
        update={"exchanges": [LLMExchange(call=1, elapsed_seconds=0.1, cached=True)]}
    )
    record = record.model_copy(update={"llm": cached})
    (folder / "run.json").write_text(record.model_dump_json(), encoding="utf-8")
    assert curator.drafting_seconds(curator.CuratorPaths.from_env()) == {"m": [80.0]}


def test_redrafting_a_run_without_saved_inputs_is_refused(
    client: TestClient, workspace: dict[str, Path], models_file: Path
) -> None:
    saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "m", 5)
    response = client.post(
        "/curator/runs/alcohol_flush-20261119T100000Z/redraft",
        json={"model_id": "local"},
    )
    assert response.status_code == 422 and "cannot be redrafted" in response.text


def test_a_run_whose_searches_did_not_finish_is_not_redrafted(
    client: TestClient, workspace: dict[str, Path], models_file: Path
) -> None:
    """Cancelled during the searches: a completion time, no draft and no
    research. A redraft would read no papers, so it is refused."""
    run_id = "alcohol_flush-20261119T100000Z"
    folder = saved_run(workspace["runs"], run_id, "m", 5)
    listed = client.get("/curator/runs", params={"trait_id": "alcohol_flush"})
    assert listed.json()[0]["researched"] is True, "it wrote a draft"
    (folder / "draft.json").unlink()
    record = RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))
    stopped = record.model_copy(
        update={
            "completed_at": record.started_at,
            "cancelled": True,
            "error": "cancelled by the curator",
        }
    )
    (folder / "run.json").write_text(stopped.model_dump_json(), encoding="utf-8")
    listed = client.get("/curator/runs", params={"trait_id": "alcohol_flush"})
    assert listed.json() == [], "a cancelled run is not listed"
    response = client.post(
        f"/curator/runs/{run_id}/redraft", json={"model_id": "local"}
    )
    assert response.status_code == 409, response.text
    assert "searches did not finish" in response.text


# --- deleting drafts, manual drafts, first pass, preview, following runs ------


def manual_draft(trait_id: str = "earwax_type") -> TraitEntry:
    """The hand-written entry as a complete manual draft of another trait."""
    entry = load_manual()
    return entry.model_copy(update={"id": trait_id, "review": Review()})


def test_a_draft_is_deleted_for_good_only_with_the_hash_it_was_opened_with(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    run_folder = workspace["runs"] / "alcohol_flush-test"
    run_folder.mkdir(parents=True)
    (run_folder / "draft.json").write_text("{}", encoding="utf-8")
    sha = opened(client, "drafts", "alcohol_flush")
    stale = client.delete(
        "/curator/entries/drafts/alcohol_flush", params={"expected_sha256": "0" * 64}
    )
    assert stale.status_code == 409 and "changed on disk" in stale.text
    deleted = client.delete(
        "/curator/entries/drafts/alcohol_flush", params={"expected_sha256": sha}
    )
    assert deleted.status_code == 204, deleted.text
    assert not (workspace["drafts"] / "alcohol_flush.json").exists()
    assert (run_folder / "draft.json").is_file(), "run folders are kept"
    again = client.delete(
        "/curator/entries/drafts/alcohol_flush", params={"expected_sha256": sha}
    )
    assert again.status_code == 404
    # A file listed as invalid is deleted with the hash the list gives.
    (workspace["drafts"] / "broken_trait.json").write_text("{", encoding="utf-8")
    [broken] = [
        e for e in client.get("/curator/entries").json() if e["state"] == "invalid"
    ]
    response = client.delete(
        "/curator/entries/drafts/broken_trait",
        params={"expected_sha256": broken["content_sha256"]},
    )
    assert response.status_code == 204, response.text
    # Catalog entries are never deleted.
    assert client.delete("/curator/entries/manual/alcohol_flush").status_code == 405


def test_a_manual_draft_is_started_saved_half_written_and_approved_when_done(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    body = {"trait_id": "earwax_type", "name": "Earwax Type", "category": "appearance"}
    created = client.post("/curator/entries/drafts", json=body)
    assert created.status_code == 201, created.text
    detail = created.json()
    assert detail["entry"] is None and detail["preview"] is None
    assert detail["draft"]["provenance"]["method"] == "manual"
    outcomes = detail["draft"]["interpretation"]["outcomes"]
    assert list(outcomes) == ["no_copies", "one_copy", "two_copies", "unavailable"]
    paths = {item["path"] for item in detail["missing"]}
    assert "texts.layers.simple" in paths and "texts.description" in paths
    assert client.post("/curator/entries/drafts", json=body).status_code == 409

    listing = {e["trait_id"]: e for e in client.get("/curator/entries").json()}
    assert listing["earwax_type"]["state"] == "draft"
    assert listing["earwax_type"]["missing"] == len(detail["missing"])

    draft = detail["draft"]
    draft["texts"]["description"] = "Wet or dry earwax."
    saved = client.put(
        "/curator/entries/drafts/earwax_type",
        json={"draft": draft, "expected_sha256": detail["content_sha256"]},
    )
    assert saved.status_code == 200, saved.text
    after = saved.json()
    assert after["draft"]["texts"]["description"] == "Wet or dry earwax."
    assert len(after["missing"]) == len(detail["missing"]) - 1

    refused = client.post(
        "/curator/entries/drafts/earwax_type/approve",
        json={"reviewer": "Curator Test", "expected_sha256": after["content_sha256"]},
    )
    assert refused.status_code == 422 and "still missing" in refused.text

    complete = manual_draft().model_dump(mode="json")
    done = client.put(
        "/curator/entries/drafts/earwax_type",
        json={"draft": complete, "expected_sha256": after["content_sha256"]},
    ).json()
    assert done["missing"] == [] and done["entry"]["id"] == "earwax_type"
    assert done["preview"]["id"] == "earwax_type"
    approved = client.post(
        "/curator/entries/drafts/earwax_type/approve",
        json={"reviewer": "Curator Test", "expected_sha256": done["content_sha256"]},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["summary"]["location"] == "manual"


def test_a_catalog_entry_saved_in_draft_form_must_be_complete_and_keep_its_method(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    detail = client.get("/curator/entries/manual/alcohol_flush").json()
    assert detail["draft"] is not None, "a manual entry is edited in its draft form"
    draft = detail["draft"]
    draft["texts"]["description"] = ""
    response = client.put(
        "/curator/entries/manual/alcohol_flush",
        json={"draft": draft, "expected_sha256": detail["content_sha256"]},
    )
    assert response.status_code == 422 and "must be complete" in response.text
    pipeline = client.get("/curator/entries/drafts/alcohol_flush").json()
    assert pipeline["draft"] is None, "a pipeline entry has no draft form"
    manual = manual_draft("alcohol_flush").model_dump(mode="json")
    crossed = client.put(
        "/curator/entries/drafts/alcohol_flush",
        json={"draft": manual, "expected_sha256": pipeline["content_sha256"]},
    )
    assert crossed.status_code == 422 and "stays one" in crossed.text


def test_the_first_pass_is_taken_once_from_a_complete_manual_draft(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    client.post(
        "/curator/entries/drafts",
        json={"trait_id": "earwax_type", "name": "Earwax", "category": "appearance"},
    )
    early = client.post("/curator/entries/drafts/earwax_type/first-pass")
    assert early.status_code == 422 and "complete" in early.text
    curator.write_entry(
        workspace["drafts"] / "manual" / "earwax_type.json", manual_draft()
    )
    before = client.get("/curator/entries/drafts/earwax_type").json()
    assert before["first_pass_taken"] is False
    taken = client.post("/curator/entries/drafts/earwax_type/first-pass")
    assert taken.status_code == 200, taken.text
    after = client.get("/curator/entries/drafts/earwax_type").json()
    assert after["first_pass_taken"] is True, "the page can say so"
    copy = workspace["first_pass"] / "manual" / "earwax_type.json"
    assert Path(taken.json()["path"]).resolve() == copy.resolve()
    assert curator.read_entry(copy).id == "earwax_type"
    twice = client.post("/curator/entries/drafts/earwax_type/first-pass")
    assert twice.status_code == 409 and "taken once" in twice.text
    pipeline = client.post("/curator/entries/drafts/alcohol_flush/first-pass")
    assert pipeline.status_code == 404


def test_preview_shows_the_pages_of_every_genotype_and_not_in_file(
    client: TestClient,
) -> None:
    entry = pipeline_draft().model_dump(mode="json")
    response = client.post("/curator/preview", json={"entry": entry})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["trait_detail"]["id"] == "alcohol_flush"
    assert body["trait_summary"]["marker_count"] == 1
    outcomes = {r["key"]: r["outcome"] for r in body["results"]}
    assert outcomes == {
        "AA": "two_copies",
        "AG": "one_copy",
        "GG": "no_copies",
        "not_in_file": "unavailable",
    }
    first = body["results"][0]
    assert first["label"].startswith("AA → ")
    assert first["card"]["outcome"] == "two_copies"
    assert first["page"]["analysis"]["markers"][0]["genotype"] == "AA"
    missing_marker = body["results"][-1]["page"]["analysis"]["markers"][0]
    assert missing_marker["status"] == "missing"
    # One rsID page per marker, as it would be with the entry approved.
    [rsid_page] = body["rsid_pages"]
    assert rsid_page["rsid"] == "rs671"
    assert [link["trait_id"] for link in rsid_page["traits"]] == ["alcohol_flush"]
    assert body["problem"] is None

    half = client.post(
        "/curator/entries/drafts",
        json={"trait_id": "earwax_type", "name": "Earwax", "category": "appearance"},
    ).json()["draft"]
    early = client.post("/curator/preview", json={"draft": half}).json()
    assert early["trait_detail"] is None and "marker" in early["problem"]
    assert early["missing"], "the missing items come along"
    assert early["rsid_pages"] == []
    assert client.post("/curator/preview", json={}).status_code == 422


def test_a_preview_says_which_marker_it_cannot_place() -> None:
    """Markers with positions on different builds: the fake upload has one
    build, so a marker without a position there reads "not in file". The
    preview says so instead of showing that without a reason."""
    from backend.services import preview as preview_module

    entry = pipeline_draft()
    [marker] = entry.markers
    only_38 = marker.model_copy(update={"placements": [marker.placement("GRCh38")]})
    only_37 = marker.model_copy(
        update={"rsid": "rs999", "placements": [marker.placement("GRCh37")]}
    )
    assert preview_module.unplaced(entry) is None
    one_build = entry.model_copy(update={"markers": [only_38]})
    assert preview_module.unplaced(one_build) is None
    mixed = entry.model_copy(update={"markers": [only_38, only_37]})
    problem = preview_module.unplaced(mixed)
    assert problem and "rs671 has no GRCh37 position" in problem


def test_a_preview_that_fails_says_why_instead_of_a_bare_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.services import preview as preview_module

    def broken(entry: TraitEntry) -> list[Any]:
        raise RuntimeError("something unexpected")

    monkeypatch.setattr(preview_module, "results", broken)
    entry = pipeline_draft().model_dump(mode="json")
    response = client.post("/curator/preview", json={"entry": entry})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["trait_detail"]["id"] == "alcohol_flush", "the trait page stays"
    assert "something unexpected" in body["problem"]


def test_unlinked_fields_are_not_counted_as_warnings(client: TestClient) -> None:
    """They are a coverage figure of a manual entry, shown on their own; in
    the list's warning count they would bury the real warnings."""
    detail = client.get("/curator/entries/manual/alcohol_flush").json()
    warnings = [c for c in detail["checks"] if c["level"] == "warning"]
    unlinked = [c for c in warnings if c["name"] == "unlinked_field"]
    assert unlinked, "the checks still list them"
    assert detail["summary"]["warnings"] == len(warnings) - len(unlinked)


def test_pipeline_output_never_replaces_a_manual_draft(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    curator.write_entry(
        workspace["drafts"] / "alcohol_flush.json", manual_draft("alcohol_flush")
    )
    run_id = "alcohol_flush-20261119T100000Z"
    saved_run(workspace["runs"], run_id, "m", 5)
    response = client.post(f"/curator/runs/{run_id}/use")
    assert response.status_code == 200, response.text
    assert response.json()["method"] == "pipeline"
    assert (workspace["drafts"] / "pipeline" / "alcohol_flush.json").is_file()
    kept = curator.read_entry(workspace["drafts"] / "alcohol_flush.json")
    assert kept.provenance.method == "manual"
    # A file that cannot be read may be a manual draft too: it is kept as well.
    broken = workspace["drafts"] / "alcohol_flush.json"
    broken.write_text("{ half a file", encoding="utf-8")
    response = client.post(f"/curator/runs/{run_id}/use")
    assert response.status_code == 200, response.text
    assert broken.read_text(encoding="utf-8") == "{ half a file"


@pytest.mark.parametrize("legacy_manual", [False, True])
def test_both_drafts_are_edited_and_deleted_independently(
    client: TestClient, workspace: dict[str, Path], legacy_manual: bool
) -> None:
    trait_id = "earwax_type"
    manual_path = (
        workspace["drafts"] / ("" if legacy_manual else "manual") / f"{trait_id}.json"
    )
    curator.write_entry(manual_path, manual_draft(trait_id))
    run_id = f"{trait_id}-20261119T100000Z"
    saved_run(workspace["runs"], run_id, "m", 5, trait_id=trait_id)
    used = client.post(f"/curator/runs/{run_id}/use")
    assert used.status_code == 200, used.text
    pipeline_path = workspace["drafts"] / "pipeline" / f"{trait_id}.json"
    assert pipeline_path.is_file() and manual_path.is_file()
    runs = client.get("/curator/runs", params={"trait_id": trait_id})
    assert runs.status_code == 200, runs.text
    assert runs.json()[0]["run_id"] == run_id
    url = f"/curator/entries/drafts/{trait_id}"
    assert client.get(url).status_code == 409, "ambiguous requests must name a method"
    entries = [
        e
        for e in client.get("/curator/entries").json()
        if e["trait_id"] == trait_id and e["location"] == "drafts"
    ]
    assert {e["method"] for e in entries} == {"manual", "pipeline"}
    assert client.get("/curator/status").json()["drafts"] == 3

    for method in ("manual", "pipeline"):
        other = pipeline_path if method == "manual" else manual_path
        unchanged = other.read_bytes()
        detail = client.get(url, params={"method": method}).json()
        field = "draft" if method == "manual" else "entry"
        data = detail[field]
        data["texts"]["description"] = f"Edited {method} description."
        saved = client.put(
            url,
            params={"method": method},
            json={field: data, "expected_sha256": detail["content_sha256"]},
        )
        assert saved.status_code == 200, saved.text
        assert (
            saved.json()[field]["texts"]["description"]
            == f"Edited {method} description."
        )
        assert other.read_bytes() == unchanged
        stale = client.delete(
            url, params={"method": method, "expected_sha256": "0" * 64}
        )
        assert stale.status_code == 409

    taken = client.post(f"{url}/first-pass")
    assert taken.status_code == 200, taken.text
    assert (
        curator.read_entry(Path(taken.json()["path"])).texts.description
        == "Edited manual description."
    )
    pipeline_bytes = pipeline_path.read_bytes()
    manual_detail = client.get(url, params={"method": "manual"}).json()
    removed = client.delete(
        url,
        params={"method": "manual", "expected_sha256": manual_detail["content_sha256"]},
    )
    assert removed.status_code == 204, removed.text
    assert not manual_path.exists() and pipeline_path.read_bytes() == pipeline_bytes
    # Starting a fresh manual draft is allowed while the pipeline draft stays.
    created = client.post(
        "/curator/entries/drafts",
        json={"trait_id": trait_id, "name": "Earwax Type", "category": "appearance"},
    )
    assert created.status_code == 201, created.text
    assert (workspace["drafts"] / "manual" / f"{trait_id}.json").is_file()
    assert pipeline_path.read_bytes() == pipeline_bytes


@pytest.mark.parametrize("first", ["manual", "pipeline"])
def test_approving_one_draft_keeps_the_other_working_copy(
    client: TestClient, workspace: dict[str, Path], first: str
) -> None:
    trait_id = "earwax_type"
    drafts = {"manual": manual_draft(trait_id), "pipeline": pipeline_draft(trait_id)}
    for method, entry in drafts.items():
        curator.write_entry(workspace["drafts"] / method / f"{trait_id}.json", entry)
    second = "pipeline" if first == "manual" else "manual"
    for method in (first, second):
        url = f"/curator/entries/drafts/{trait_id}"
        detail = client.get(url, params={"method": method}).json()
        response = client.post(
            f"{url}/approve",
            params={"method": method},
            json={
                "reviewer": "Test curator",
                "force": True,
                "expected_sha256": detail["content_sha256"],
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["summary"]["location"] == method
        assert not (workspace["drafts"] / method / f"{trait_id}.json").exists()
        assert (workspace["root"] / method / f"{trait_id}.json").is_file()
        if method == first:
            assert (workspace["drafts"] / second / f"{trait_id}.json").is_file()


def test_manual_creation_ignores_an_existing_pipeline_draft(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    pipeline = workspace["drafts"] / "alcohol_flush.json"
    before = pipeline.read_bytes()
    created = client.post(
        "/curator/entries/drafts",
        json={
            "trait_id": "alcohol_flush",
            "name": "Alcohol Flush",
            "category": "health",
        },
    )
    assert created.status_code == 201, created.text
    assert pipeline.read_bytes() == before
    assert created.json()["summary"]["method"] == "manual"
    assert (
        client.get(
            "/curator/entries/drafts/alcohol_flush", params={"method": "pipeline"}
        ).json()["summary"]["method"]
        == "pipeline"
    )


def test_runs_are_followed_live_and_cancelled(
    client: TestClient, workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "m", 5)
    record = RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))
    finished = client.get(f"/curator/runs/{record.run_id}")
    assert finished.status_code == 200 and finished.json()["run_id"] == record.run_id
    assert client.get("/curator/runs/active").json() == []
    assert client.post(f"/curator/runs/{record.run_id}/cancel").status_code == 404

    live = record.model_copy(update={"completed_at": None, "warnings": ["slow"]})
    running = run_module.ActiveRun(
        run_id=record.run_id,
        kind="redraft",
        trait_id=record.trait_id,
        trait_name=record.trait_name,
        started_at=record.started_at,
        record=live,
        model="qwen2.5:7b",
        step="draft_llm",
    )
    monkeypatch.setattr(run_module, "RUNNING", {record.run_id: running})
    monkeypatch.setattr("backend.services.curator.RUNNING", run_module.RUNNING)
    [active] = client.get("/curator/runs/active").json()
    assert active["kind"] == "redraft" and active["step"] == "draft_llm"
    assert active["model"] == "qwen2.5:7b" and active["cancelling"] is False
    assert client.get(f"/curator/runs/{record.run_id}").json()["warnings"] == ["slow"]
    [summary] = client.get("/curator/runs", params={"trait_id": "alcohol_flush"}).json()
    assert summary["status"] == "running" and summary["warning_count"] == 1
    cancelled = client.post(f"/curator/runs/{record.run_id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["cancelling"] is True
    assert running.cancel.is_set()


def test_only_finished_runs_are_listed(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    """A run stopped without finishing, a cancelled one and a discovery (no
    drafter, no draft) are not listed; a finished run is, with its status."""
    stopped = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "m", 5)
    record = RunRecord.model_validate_json((stopped / "run.json").read_text("utf-8"))
    (stopped / "run.json").write_text(
        record.model_copy(update={"completed_at": None}).model_dump_json(),
        encoding="utf-8",
    )
    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T110000Z", "m", 5)
    cancelled = record.model_copy(
        update={
            "run_id": folder.name,
            "cancelled": True,
            "error": "cancelled by the curator",
        }
    )
    (folder / "run.json").write_text(cancelled.model_dump_json(), encoding="utf-8")
    found = saved_run(workspace["runs"], "alcohol_flush-20261119T113000Z", "m", 5)
    (found / "draft.json").unlink()
    discovery = record.model_copy(
        update={"run_id": found.name, "drafter": None, "llm": None}
    )
    (found / "run.json").write_text(discovery.model_dump_json(), encoding="utf-8")
    done = saved_run(workspace["runs"], "alcohol_flush-20261119T120000Z", "m", 5)
    statuses = {
        r["run_id"]: r["status"]
        for r in client.get(
            "/curator/runs", params={"trait_id": "alcohol_flush"}
        ).json()
    }
    assert statuses == {done.name: "ok"}


def test_a_run_is_listed_with_its_seed_and_can_be_deleted(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    from backend.services.research.types import RunInputs, Seed

    folder = saved_run(workspace["runs"], "alcohol_flush-20261119T100000Z", "m", 5)
    seed = Seed(
        trait_id="alcohol_flush", name="Alcohol Flush Reaction", category="health"
    )
    (folder / "inputs.json").write_text(
        RunInputs(seed=seed, limit=12).model_dump_json(), encoding="utf-8"
    )
    [summary] = client.get("/curator/runs", params={"trait_id": "alcohol_flush"}).json()
    assert summary["seed"]["name"] == "Alcohol Flush Reaction"
    assert summary["limit"] == 12
    response = client.delete(f"/curator/runs/{folder.name}")
    assert response.status_code == 204, response.text
    assert not folder.exists()
    assert client.delete(f"/curator/runs/{folder.name}").status_code == 404


def test_the_run_of_the_approved_entry_is_not_deleted(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    run_id = "alcohol_flush-20261119T100000Z"
    saved_run(workspace["runs"], run_id, "m", 5)
    entry = pipeline_draft()
    entry = entry.model_copy(
        update={"provenance": entry.provenance.model_copy(update={"run_id": run_id})}
    )
    curator.write_entry(workspace["drafts"] / "alcohol_flush.json", entry)
    detail = client.get("/curator/entries/drafts/alcohol_flush").json()
    assert detail["summary"]["same_as_approved"] is None, "nothing approved yet"
    approved = client.post(
        "/curator/entries/drafts/alcohol_flush/approve",
        json={
            "reviewer": "Curator Test",
            "force": True,
            "expected_sha256": detail["content_sha256"],
        },
    )
    assert approved.status_code == 200, approved.text
    response = client.delete(f"/curator/runs/{run_id}")
    assert response.status_code == 409 and "approved" in response.text
    # The approved run used again as a draft: the same content, until edited.
    used = client.post(f"/curator/runs/{run_id}/use")
    assert used.status_code == 200, used.text
    drafts = [
        e
        for e in client.get("/curator/entries").json()
        if e["location"] == "drafts" and e["trait_id"] == "alcohol_flush"
    ]
    assert (
        drafts and drafts[0]["same_as_approved"] is False
    ), "the run's draft differs from the approved file (its keywords)"
    curator.write_entry(workspace["drafts"] / "pipeline" / "alcohol_flush.json", entry)
    detail = client.get("/curator/entries/drafts/alcohol_flush").json()
    assert detail["summary"]["same_as_approved"] is True


def test_a_complete_manual_draft_with_a_blank_optional_value_can_be_approved(
    client: TestClient, workspace: dict[str, Path]
) -> None:
    """A hand-edited file with "doi": "" is complete once the blank value is
    left out: approval must not answer "0 things are still missing"."""
    data = manual_draft().model_dump(mode="json")
    data["evidence"]["sources"][1]["doi"] = ""
    path = workspace["drafts"] / "earwax_type.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    detail = client.get("/curator/entries/drafts/earwax_type").json()
    assert detail["missing"] == [] and detail["entry"] is not None
    approved = client.post(
        "/curator/entries/drafts/earwax_type/approve",
        json={"reviewer": "Curator Test", "expected_sha256": detail["content_sha256"]},
    )
    assert approved.status_code == 200, approved.text


def test_a_running_run_is_listed_before_it_has_a_run_json(
    client: TestClient, workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timezone

    record = RunRecord(
        run_id="alcohol_flush-20261119T130000Z",
        trait_id="alcohol_flush",
        trait_name="Alcohol Flush Reaction",
        started_at=datetime(2026, 11, 19, 13, 0, tzinfo=timezone.utc),
    )
    running = run_module.ActiveRun(
        run_id=record.run_id,
        kind="research",
        trait_id=record.trait_id,
        trait_name=record.trait_name,
        started_at=record.started_at,
        record=record,
        step="acquire",
    )
    monkeypatch.setattr(run_module, "RUNNING", {record.run_id: running})
    monkeypatch.setattr("backend.services.curator.RUNNING", run_module.RUNNING)
    [summary] = client.get("/curator/runs", params={"trait_id": "alcohol_flush"}).json()
    assert summary["run_id"] == record.run_id and summary["status"] == "running"
    assert summary["has_draft"] is False


def test_a_draft_without_results_still_previews_its_trait_page(
    client: TestClient,
) -> None:
    draft = manual_draft().model_dump(mode="json")
    draft["interpretation"]["rules"] = []
    for row in draft["markers"][0]["genotype_meanings"]:
        row["outcome"] = None
    body = client.post("/curator/preview", json={"draft": draft}).json()
    assert body["trait_detail"]["name"] == draft["name"]
    assert body["trait_summary"] is not None
    assert body["results"] == [] and "rule" in body["problem"]
