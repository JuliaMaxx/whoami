"""Replay: a run on the recorded fixtures is replayed offline to the same draft,
and a changed saved response is refused before anything runs."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.services.research import run as run_module
from backend.services.research.__main__ import main
from backend.services.research.refsnp import REFSNP_URL
from backend.services.research.replay import ReplayError, replay

from .test_acquire import FIXTURES, FakeFetch, answers, seed

ROOT = Path(__file__).resolve().parents[4]
PROMPTS = ROOT / "curation" / "prompts"
NOW = datetime(2026, 11, 15, 9, 30, tzinfo=timezone.utc)


def network() -> FakeFetch:
    """The acquisition fixtures plus the RefSNP records that are saved."""
    replies = answers()
    for path in FIXTURES.glob("refsnp-rs*.json"):
        number = path.stem.removeprefix("refsnp-rs")
        replies[REFSNP_URL.format(number=number)] = (200, path.read_bytes())
    return FakeFetch(replies)


def original_run(tmp_path: Path) -> Path:
    seeds = tmp_path / "seeds.json"
    seeds.write_text(
        json.dumps({"traits": [seed().model_dump(mode="json")]}), encoding="utf-8"
    )
    record = run_module.research(
        "Alcohol Flush Reaction",
        seeds_path=seeds,
        runs_dir=tmp_path / "runs",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "cache",
        prompts_dir=PROMPTS,
        fetch=network(),
        use_llm=False,
        limit=6,
        now=lambda: NOW,
    )
    assert record.error is None and record.drafter == "template"
    return tmp_path / "runs" / record.run_id


def test_replay_rebuilds_the_same_draft_offline(tmp_path: Path) -> None:
    run_dir = original_run(tmp_path)
    inputs = json.loads((run_dir / "inputs.json").read_text(encoding="utf-8"))
    urls = [response["url"] for response in inputs["responses"]]
    assert REFSNP_URL.format(number="671") in urls, "RefSNP answers are saved too"
    result = replay(run_dir, work_dir=tmp_path / "replay")
    assert result.error is None and result.comparable
    assert result.identical, result.differences
    assert result.verified_responses == len(set(urls))
    assert (
        tmp_path / "replay" / "cache" / "rs671.json"
    ).is_file(), (
        "the replay resolves into a cache of its own, through the saved answers"
    )
    assert main(["replay", str(run_dir)]) == 0


def test_replay_refuses_a_changed_response(tmp_path: Path) -> None:
    run_dir = original_run(tmp_path)
    saved = run_dir / "responses" / "001.json"
    saved.write_bytes(saved.read_bytes().replace(b"ALDH2", b"ALDH3"))
    with pytest.raises(ReplayError, match="response 001 .* was changed"):
        replay(run_dir, work_dir=tmp_path / "replay")
    assert main(["replay", str(run_dir)]) == 1


def test_replay_reports_a_draft_that_differs(tmp_path: Path) -> None:
    run_dir = original_run(tmp_path)
    draft = json.loads((run_dir / "draft.json").read_text(encoding="utf-8"))
    draft["texts"]["description"] = "Edited by hand."
    (run_dir / "draft.json").write_text(json.dumps(draft), encoding="utf-8")
    result = replay(run_dir, work_dir=tmp_path / "replay")
    assert result.identical is False
    assert result.differences == [
        f"texts.description: {json.dumps('Edited by hand.')} != "
        + json.dumps(
            json.loads(
                next((tmp_path / "replay" / "runs").glob("*/draft.json")).read_text(
                    encoding="utf-8"
                )
            )["texts"]["description"]
        )[:80]
    ]


def test_cli_limit_is_capped_like_the_api(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["Alcohol flushing", "--limit", "21"])
    assert "between 1 and 20" in capsys.readouterr().err


class EmptyModel:
    """A model endpoint that finds nothing and counts what it is asked."""

    def __init__(self) -> None:
        self.asked = 0

    def __call__(
        self, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        if body is None:
            return 200, b'{"data": [{"id": "llama3.1:8b"}]}'
        if b"TEXT START" in body:  # a paper; a failed draft is asked again
            self.asked += 1
        reply = {"choices": [{"message": {"content": '{"findings": []}'}}]}
        return 200, json.dumps(reply).encode("utf-8")


def test_resume_reuses_saved_responses_and_cached_model_replies(
    tmp_path: Path,
) -> None:
    from backend.services.research.llm import LLMClient, LLMConfig
    from backend.services.research.replay import resume

    run_dir = original_run(tmp_path)
    seeds = tmp_path / "seeds.json"
    declared = seed().model_copy(
        update={
            "phenotype_terms": ["facial flushing"],
            "allele_aliases": {"rs671": {"ALDH2*2": "A"}},
        }
    )
    seeds.write_text(
        json.dumps({"traits": [declared.model_dump(mode="json")]}), encoding="utf-8"
    )

    def again(model: EmptyModel) -> Path:
        record = resume(
            run_dir,
            llm=LLMClient(LLMConfig(base_url="http://fake/v1"), transport=model),
            llm_cache_dir=tmp_path / "llm-cache",
            seeds_path=seeds,
            runs_dir=tmp_path / "resumed",
            drafts_dir=tmp_path / "drafts",
            cache_dir=tmp_path / "resume-cache",
            prompts_dir=PROMPTS,
        )
        assert record.error is None and record.llm is not None
        return tmp_path / "resumed" / record.run_id

    first = EmptyModel()
    resumed = again(first)
    assert first.asked == 0, "the model reads no papers"
    inputs = json.loads((resumed / "inputs.json").read_text(encoding="utf-8"))
    assert inputs["seed"]["phenotype_terms"] == ["facial flushing"]
    assert inputs["seed"]["allele_aliases"] == {"rs671": {"ALDH2*2": "A"}}


def test_a_run_killed_while_drafting_can_be_resumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run folder is saved before the model drafts: a copy taken at that
    moment (what a killed process leaves) has every request, the background
    included, and a resume finishes it."""
    import shutil

    from backend.services.research.llm import LLMClient, LLMConfig
    from backend.services.research.replay import resume

    killed = tmp_path / "killed"
    drafting = run_module._draft

    def kill_while_drafting(run: run_module.Run, *args: Any, **kwargs: Any) -> Any:
        shutil.copytree(run.run_dir, killed)
        assert run.record.run_id in run_module.RUNNING, "listed as running"
        return drafting(run, *args, **kwargs)

    monkeypatch.setattr(run_module, "_draft", kill_while_drafting)
    seeds = tmp_path / "seeds.json"
    seeds.write_text(
        json.dumps({"traits": [seed().model_dump(mode="json")]}), encoding="utf-8"
    )

    def client() -> LLMClient:
        return LLMClient(LLMConfig(base_url="http://fake/v1"), transport=EmptyModel())

    record = run_module.research(
        "Alcohol Flush Reaction",
        seeds_path=seeds,
        runs_dir=tmp_path / "runs",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "cache",
        prompts_dir=PROMPTS,
        fetch=network(),
        llm=client(),
        limit=6,
        now=lambda: NOW,
    )
    assert record.error is None
    assert record.run_id not in run_module.RUNNING, "no longer running"
    stopped = replay(killed, work_dir=tmp_path / "replay")
    assert stopped.comparable is False and stopped.identical is None
    assert any("did not finish" in note for note in stopped.notes)
    saved = json.loads((killed / "run.json").read_text(encoding="utf-8"))
    assert saved["completed_at"] is None and saved["draft_path"] is None
    inputs = json.loads((killed / "inputs.json").read_text(encoding="utf-8"))
    assert any(r["id"].startswith("background-") for r in inputs["responses"])

    monkeypatch.setattr(run_module, "_draft", drafting)
    resumed = resume(
        killed,
        llm=client(),
        llm_cache_dir=None,
        seeds_path=seeds,
        runs_dir=tmp_path / "resumed",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "resume-cache",
        prompts_dir=PROMPTS,
    )
    assert resumed.error is None and resumed.draft_path is not None
    assert resumed.background == record.background, "the same input, not less"
    assert record.source_run == record.run_id, "a research run is its own source"
    assert resumed.source_run == record.run_id, "a redraft names the research"
    again = resume(
        tmp_path / "resumed" / resumed.run_id,
        llm=client(),
        llm_cache_dir=None,
        seeds_path=seeds,
        runs_dir=tmp_path / "resumed",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "resume-cache",
        prompts_dir=PROMPTS,
    )
    assert again.source_run == record.run_id, "a redraft of a redraft too"
    assert not run_module.RUNNING, "every run is released"
    assert not list(killed.glob("*.part")), "every save is renamed into place"


def test_a_save_waits_for_a_reader_then_writes_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows refuses to rename over a file another process has open."""
    import os

    monkeypatch.setattr(run_module, "REPLACE_WAIT", 0)
    refusals = iter([True, True, False])
    real = os.replace

    def busy_then_free(source: Path, target: Path) -> None:
        if next(refusals):
            raise PermissionError("in use")
        real(source, target)

    monkeypatch.setattr(run_module.os, "replace", busy_then_free)
    source, target = tmp_path / "run.json.part", tmp_path / "run.json"
    source.write_text("new", encoding="utf-8")
    target.write_text("old", encoding="utf-8")
    run_module.replace_file(source, target)
    assert target.read_text(encoding="utf-8") == "new" and not source.exists()

    def always_busy(source: Path, target: Path) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(run_module.os, "replace", always_busy)
    source.write_text("newer", encoding="utf-8")
    run_module.replace_file(source, target)
    assert target.read_text(encoding="utf-8") == "newer", "written in place"
    assert not source.exists()


def test_resume_picks_up_an_effect_declared_after_the_run(tmp_path: Path) -> None:
    """The original run had no effect (educational); the curator declares one
    in seeds.json and resumes: a decision table, with no new request."""
    from backend.services.research.llm import LLMClient, LLMConfig
    from backend.services.research.replay import resume
    from backend.services.research.types import Effect

    from .fakes import results

    run_dir = original_run(tmp_path)
    old = json.loads((run_dir / "draft.json").read_text(encoding="utf-8"))
    assert old["interpretation"]["strategy"] == "educational"
    declared = seed().model_copy(
        update={
            "effect": Effect(
                rsid="rs671", allele="A", results=results(), pmid="2562960"
            )
        }
    )
    seeds = tmp_path / "seeds.json"
    seeds.write_text(
        json.dumps({"traits": [declared.model_dump(mode="json")]}), encoding="utf-8"
    )
    record = resume(
        run_dir,
        llm=LLMClient(LLMConfig(base_url="http://fake/v1"), transport=EmptyModel()),
        llm_cache_dir=tmp_path / "llm-cache",
        seeds_path=seeds,
        runs_dir=tmp_path / "resumed",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "resume-cache",
        prompts_dir=PROMPTS,
        overwrite=True,
    )
    assert record.error is None
    # The new requests are the GWAS lookup of the newly declared marker and
    # the model's background; the saved run answers neither, so the papers set
    # the evidence level and the prompt goes without the background.
    missing = [w for w in record.warnings if "not fetched by the original run" in w]
    assert any("GWAS associations of rs671" in w for w in missing)
    assert all(
        "GWAS associations of rs671" in w or "NCBI Gene" in w or "Wikipedia" in w
        for w in missing
    )
    assert any(
        "lookup of the deciding marker is not in the saved run" in w
        for w in record.warnings
    )
    draft = json.loads(Path(record.draft_path or "").read_text(encoding="utf-8"))
    table = draft["interpretation"]
    assert table["strategy"] == "decision_table" and table["primary_marker"] == "rs671"
    assert table["outcomes"]["one_copy"]["tone"] == "likely"
    assert table["outcomes"]["one_copy"]["label"] == "Flushes"
    assert not [c for c in record.checks if c.level == "error"], record.checks


def test_one_local_model_drafts_at_a_time_and_hosted_ones_are_free() -> None:
    """Ollama would queue a second local draft behind the first, and the
    waiting would count as drafting time; a hosted model does not queue."""
    from backend.services.research.llm import LLMClient, LLMConfig

    local = LLMClient(LLMConfig(base_url="http://127.0.0.1:11434/v1"))
    hosted = LLMClient(LLMConfig(base_url="https://example.test/v1"))
    inside: list[str] = []

    def while_a_local_draft_runs() -> str:
        assert run_module.local_model_busy()
        with pytest.raises(run_module.LocalModelBusy):
            run_module.holding_local_model(local, lambda: "second local draft")
        inside.append(run_module.holding_local_model(hosted, lambda: "hosted"))
        inside.append(run_module.holding_local_model(None, lambda: "template"))
        return "done"

    assert run_module.holding_local_model(local, while_a_local_draft_runs) == "done"
    assert inside == ["hosted", "template"]

    def fails() -> None:
        raise ValueError("the run broke")

    with pytest.raises(ValueError):
        run_module.holding_local_model(local, fails)
    assert not run_module.local_model_busy(), "released after an error too"
