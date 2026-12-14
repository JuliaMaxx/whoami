"""Following and cancelling a run: the active-run map, the check points
(steps, requests, model calls, streamed lines) and what a cancelled run
leaves behind."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import Provenance, TraitEntry
from backend.services.research import llm as llm_module
from backend.services.research import run as run_module
from backend.services.research.cancel import CANCELLED, RunCancelled
from backend.services.research.types import Acquisition, ResolvedMarker, RunRecord

from . import fakes
from .test_run import NOW, fake_acquire, folders, research  # noqa: F401

__all__ = ["folders"]


def test_a_cancel_between_requests_stops_the_run_without_a_draft(
    folders: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """The fake fetch plays the curator: during the first request it cancels
    the run, so the next request (a RefSNP lookup) raises instead."""
    seen: list[dict[str, Any]] = []

    def acquire_one_request(
        seed: Any, *, destination: Path, fetch: Any, limit: int
    ) -> Acquisition:
        fetch("https://example.org/search")
        return fake_acquire(seed, destination=destination, fetch=fetch, limit=limit)

    def resolve_with_a_request(
        rsid: str, *, cache_dir: Path, fetch: Any
    ) -> ResolvedMarker:
        fetch(f"https://example.org/refsnp/{rsid}")
        return fakes.resolved()[rsid]

    def fetch(url: str) -> tuple[int, bytes]:
        [active] = run_module.RUNNING.values()
        seen.append({"kind": active.kind, "step": active.step, "url": url})
        assert run_module.cancel_run(active.run_id)
        return 200, b"{}"

    monkeypatch.setattr(run_module.acquire_module, "acquire", acquire_one_request)
    monkeypatch.setattr(run_module.refsnp_module, "resolve", resolve_with_a_request)
    record = run_module.research(
        "Alcohol flushing",
        seed=fakes.seed(),
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=fetch,
        use_llm=False,
        now=lambda: NOW,
    )
    assert seen == [
        {"kind": "research", "step": "acquire", "url": "https://example.org/search"}
    ], "the second request never went out"
    assert record.cancelled is True and record.error == CANCELLED
    assert record.draft_path is None
    assert not record.researched, "the searches did not finish: no redraft"
    assert not (folders["drafts"] / "alcohol_flush.json").exists()
    failed = [step for step in record.steps if step.status == "failed"]
    assert failed[-1].name == "resolve rs671" and failed[-1].detail == CANCELLED
    assert record.completed_at is not None and not run_module.RUNNING
    saved = RunRecord.model_validate_json(
        (folders["runs"] / record.run_id / "run.json").read_text("utf-8")
    )
    assert (
        saved.cancelled and (folders["runs"] / record.run_id / "inputs.json").is_file()
    )


def test_a_cancel_while_the_model_drafts_writes_no_template_draft(
    folders: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """The fake model client: the curator cancels while the model drafts, so
    the model call raises, and the run neither falls back to the template
    nor writes a draft. The local-model slot is free again."""

    def drafting_until_cancelled(
        *args: Any, llm: Any, prompts_dir: Path, provenance: Provenance, **kwargs: Any
    ) -> TraitEntry:
        [active] = run_module.RUNNING.values()
        assert active.step == "draft_llm" and active.model == "fake-model"
        assert llm.cancel is active.cancel, "the run hands its event to the client"
        run_module.cancel_run(active.run_id)
        llm.complete_json("system", "user")  # raises before any request
        raise AssertionError("not reached")

    monkeypatch.setattr(
        run_module.draft_module, "draft_entry", drafting_until_cancelled
    )
    transport = fakes.FakeTransport([(200, {"never": "sent"})])
    client = fakes.client(transport)
    record = research(folders, llm=client)
    assert record.cancelled and record.error == CANCELLED
    assert transport.requests == [], "no model request after the cancel"
    names = [step.name for step in record.steps]
    assert "draft_template" not in names and names[-1] == "draft_llm"
    assert record.steps[-1].detail == CANCELLED
    assert record.draft_path is None and not run_module.RUNNING


def test_the_active_run_lists_its_kind_and_a_redraft_is_named_so(
    folders: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    kinds: list[str] = []

    def note(
        seed: Any, *, destination: Path, fetch: Any, limit: int, **kw: Any
    ) -> Acquisition:
        kinds.append(next(iter(run_module.RUNNING.values())).kind)
        return fake_acquire(seed, destination=destination, fetch=fetch, limit=limit)

    monkeypatch.setattr(run_module.acquire_module, "acquire", note)
    research(folders, use_llm=False)
    research(folders, use_llm=False, source_run="alcohol_flush-earlier")
    research(folders, use_llm=False, discover=True)
    assert kinds == ["research", "redraft", "discover"]
    assert not run_module.cancel_run("nope"), "not running: nothing to cancel"


class StreamedResponse:
    """A streamed HTTP answer that records whether it was closed."""

    def __init__(self, lines: list[bytes]) -> None:
        self.lines = lines
        self.status = 200
        self.closed = False
        self.read_lines = 0

    def __iter__(self) -> Iterator[bytes]:
        for line in self.lines:
            self.read_lines += 1
            yield line

    def __enter__(self) -> "StreamedResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        self.closed = True


def test_the_stream_is_closed_on_the_first_line_after_a_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [json.dumps({"message": {"content": "x"}}).encode() + b"\n"] * 5
    response = StreamedResponse(lines)
    monkeypatch.setattr(llm_module, "urlopen", lambda request, timeout: response)
    asked = {"count": 0}

    def stop_after_two() -> bool:
        asked["count"] += 1
        return asked["count"] > 2

    send = llm_module.urllib_transport(5, 5, stop_after_two)
    with pytest.raises(RunCancelled):
        send("http://127.0.0.1:11434/api/chat", {}, b"{}")
    assert response.closed and response.read_lines == 3, "stopped mid-stream"
    # Without a stop hook the whole stream is read.
    whole = StreamedResponse(lines)
    monkeypatch.setattr(llm_module, "urlopen", lambda request, timeout: whole)
    status, body = llm_module.urllib_transport(5, 5)("http://x/api/chat", {}, b"{}")
    assert status == 200 and whole.read_lines == 5


@pytest.mark.parametrize("manual_folder", ["", "manual"])
def test_a_pipeline_run_never_replaces_a_manual_draft(
    folders: dict[str, Path],  # noqa: F811
    manual_folder: str,
) -> None:
    """Even with overwrite on, a legacy manual draft stays and the pipeline
    gets its own working draft."""
    folders["drafts"].mkdir(parents=True)
    manual = folders["drafts"] / manual_folder / "alcohol_flush.json"
    manual.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"id": "alcohol_flush", "provenance": {"method": "manual"}})
    manual.write_text(text, encoding="utf-8")
    record = research(folders, use_llm=False, overwrite=True)
    assert record.error is None
    assert manual.read_text(encoding="utf-8") == text, "untouched"
    assert record.draft_path == str(
        folders["drafts"] / "pipeline" / "alcohol_flush.json"
    )
    assert Path(record.draft_path).is_file()


def test_a_pipeline_run_never_replaces_a_draft_it_cannot_read(
    folders: dict[str, Path],  # noqa: F811
) -> None:
    """A file that cannot be read may be a manual draft too: it stays, even
    with overwrite on."""
    folders["drafts"].mkdir(parents=True)
    broken = folders["drafts"] / "alcohol_flush.json"
    broken.write_text("{ half a file", encoding="utf-8")
    record = research(folders, use_llm=False, overwrite=True)
    assert broken.read_text(encoding="utf-8") == "{ half a file", "untouched"
    assert record.draft_path == str(
        folders["drafts"] / "pipeline" / "alcohol_flush.json"
    )
    assert Path(record.draft_path).is_file()


@pytest.mark.parametrize(
    "content", ["{ broken", '{"provenance": {"method": "manual"}}']
)
def test_an_unusable_pipeline_working_file_is_preserved(
    folders: dict[str, Path],
    content: str,  # noqa: F811
) -> None:
    target = folders["drafts"] / "pipeline" / "alcohol_flush.json"
    target.parent.mkdir(parents=True)
    target.write_text(content, encoding="utf-8")
    record = research(folders, use_llm=False, overwrite=True)
    assert record.error is None
    assert target.read_text(encoding="utf-8") == content
    assert record.draft_path == str(folders["runs"] / record.run_id / "draft.json")


def test_a_cancelled_request_is_not_listed_as_made(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    """A cancel before a recorded request (RefSNP) leaves no empty entry in
    inputs.json for a request that never went out."""

    def resolve_with_a_request(
        rsid: str, *, cache_dir: Path, fetch: Any
    ) -> ResolvedMarker:
        [active] = run_module.RUNNING.values()
        run_module.cancel_run(active.run_id)
        fetch(f"https://example.org/refsnp/{rsid}")
        raise AssertionError("not reached")

    monkeypatch.setattr(run_module.refsnp_module, "resolve", resolve_with_a_request)
    record = research(folders, use_llm=False)
    assert record.cancelled
    inputs = json.loads(
        (folders["runs"] / record.run_id / "inputs.json").read_text("utf-8")
    )
    assert not [r for r in inputs["responses"] if r["id"].startswith("refsnp-")]
