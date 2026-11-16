"""Replay: a run on the recorded fixtures is replayed offline to the same draft,
and a changed saved response is refused before anything runs."""

import json
from datetime import datetime, timezone
from pathlib import Path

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
            return 200, b'{"data": []}'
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
    assert first.asked > 0, "the model is asked on the first resume"
    inputs = json.loads((resumed / "inputs.json").read_text(encoding="utf-8"))
    assert inputs["seed"]["phenotype_terms"] == ["facial flushing"]
    assert inputs["seed"]["allele_aliases"] == {"rs671": {"ALDH2*2": "A"}}
    second = EmptyModel()
    again(second)
    assert second.asked == 0, "every paper's reply comes from the cache"
