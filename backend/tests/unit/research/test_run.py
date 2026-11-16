"""The orchestrator with every external step faked: timing, fallback, failures."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import Finding, Provenance, Source, TraitEntry
from backend.services.research import run as run_module
from backend.services.research.assemble import assemble_entry
from backend.services.research.llm import LLMError, LLMUnavailable
from backend.services.research.types import Acquisition, ResolvedMarker, Seed

from . import fakes

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
TEMPLATE_DRAFTER = run_module.templates_module.draft_entry  # before any patch


def fake_acquire(
    seed: Seed, *, destination: Path, fetch: Any, limit: int
) -> Acquisition:
    (destination / "responses").mkdir(exist_ok=True)
    return Acquisition(documents=fakes.documents(), warnings=["first pages only"])


def fake_resolve(rsid: str, *, cache_dir: Path, fetch: Any) -> ResolvedMarker:
    return fakes.resolved()[rsid]


def fake_structured(
    seed: Seed, acquisition: Acquisition, resolved: dict[str, ResolvedMarker]
) -> tuple[list[Source], list[Finding]]:
    return fakes.sources(), fakes.findings()


def fake_template(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[str]],
    sources: list[Source],
    findings: list[Finding],
    *,
    provenance: Provenance,
) -> TraitEntry:
    return assemble_entry(
        seed, resolved, alleles, sources, findings, fakes.content(), provenance  # type: ignore[arg-type]
    )


def fake_llm_draft(
    *args: Any,
    llm: Any,
    prompts_dir: Path,
    provenance: Provenance,
    notes: list[str] | None = None,
) -> TraitEntry:
    seed, resolved, alleles, sources, findings, _documents = args
    llm.calls += 1
    content = fakes.content()
    content.keywords = ["model-drafted"]
    return assemble_entry(
        seed, resolved, alleles, sources, findings, content, provenance
    )


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    monkeypatch.setattr(run_module.acquire_module, "acquire", fake_acquire)
    monkeypatch.setattr(run_module.refsnp_module, "resolve", fake_resolve)
    monkeypatch.setattr(
        run_module.findings_module, "structured_findings", fake_structured
    )
    monkeypatch.setattr(run_module.findings_module, "llm_findings", lambda *a, **k: [])
    monkeypatch.setattr(run_module.templates_module, "draft_entry", fake_template)
    monkeypatch.setattr(run_module.draft_module, "draft_entry", fake_llm_draft)
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "draft.md").write_text("prompt v1", encoding="utf-8")
    return {
        "runs": tmp_path / "runs",
        "drafts": tmp_path / "drafts",
        "cache": tmp_path / "cache",
        "prompts": prompts,
    }


def research(folders: dict[str, Path], **kwargs: Any) -> Any:
    return run_module.research(
        "Alcohol flushing",
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=lambda url: (200, b"{}"),
        now=lambda: NOW,
        **kwargs,
    )


def test_template_fallback_when_the_model_endpoint_is_down(
    folders: dict[str, Path],
) -> None:
    record = research(folders, llm=fakes.client(fakes.FakeTransport([], None)))
    assert record.error is None and record.drafter == "template"
    assert any("no model endpoint" in warning for warning in record.warnings)
    assert "first pages only" in record.warnings
    assert record.run_id == "alcohol_flush-20261114T120000Z"
    names = [step.name for step in record.steps]
    assert names == [
        "acquire",
        "resolve rs671",
        "findings",
        "studied_alleles rs671",
        "draft_template",
        "checks",
    ]
    assert all(step.status == "ok" for step in record.steps)
    run_dir = folders["runs"] / record.run_id
    inputs = json.loads((run_dir / "inputs.json").read_text(encoding="utf-8"))
    assert inputs["seed"]["trait_id"] == "alcohol_flush" and inputs["limit"] == 10
    saved = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert saved["drafter"] == "template" and saved["completed_at"]
    draft = TraitEntry.model_validate(
        json.loads((folders["drafts"] / "alcohol_flush.json").read_text("utf-8"))
    )
    assert draft.provenance.run_id == record.run_id
    assert draft.provenance.prompt_version is None, "no prompt was used"
    assert (run_dir / "draft.json").is_file()


def test_model_draft_is_used_when_the_endpoint_answers(
    folders: dict[str, Path],
) -> None:
    llm = fakes.client(fakes.FakeTransport([], 200))
    record = research(folders, llm=llm)
    assert record.error is None and record.drafter == "llm"
    assert record.llm is not None and record.llm.calls == 1
    assert record.llm.prompt_version and len(record.llm.prompt_version) == 12
    assert "llm_findings" in [step.name for step in record.steps]
    draft = json.loads((folders["drafts"] / "alcohol_flush.json").read_text("utf-8"))
    assert "model-drafted" in draft["keywords"]
    assert draft["provenance"]["prompt_version"] == record.llm.prompt_version
    assert llm.log_dir == folders["runs"] / record.run_id / "llm"


def test_model_failure_falls_back_and_is_recorded(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(*args: Any, **kwargs: Any) -> TraitEntry:
        raise LLMError("the model returned invalid JSON")

    monkeypatch.setattr(run_module.draft_module, "draft_entry", failing)
    record = research(folders, llm=fakes.client(fakes.FakeTransport([], 200)))
    assert record.error is None and record.drafter == "template"
    failed = next(step for step in record.steps if step.name == "draft_llm")
    assert failed.status == "failed" and "invalid JSON" in (failed.detail or "")


def test_unresolvable_markers_fail_the_run_visibly(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_marker(rsid: str, **kwargs: Any) -> ResolvedMarker:
        raise LLMUnavailable("RefSNP down")  # any exception type is recorded

    monkeypatch.setattr(run_module.refsnp_module, "resolve", no_marker)
    record = research(folders, use_llm=False)
    assert record.error == "RuntimeError: no marker could be resolved; nothing to draft"
    assert record.draft_path is None and record.drafter is None
    resolve = next(step for step in record.steps if step.name == "resolve rs671")
    assert resolve.status == "failed" and "RefSNP down" in (resolve.detail or "")
    assert (folders["runs"] / record.run_id / "run.json").is_file()
    assert not (folders["drafts"] / "alcohol_flush.json").exists()


def test_existing_draft_is_kept_unless_overwrite(folders: dict[str, Path]) -> None:
    first = research(folders, use_llm=False)
    target = folders["drafts"] / "alcohol_flush.json"
    target.write_text("{}", encoding="utf-8")  # a curator's edited draft
    later = datetime(2026, 11, 14, 13, 0, tzinfo=timezone.utc)
    second = run_module.research(
        "alcohol_flush",
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=lambda url: (200, b"{}"),
        now=lambda: later,
        use_llm=False,
    )
    assert first.run_id != second.run_id
    assert target.read_text(encoding="utf-8") == "{}"
    assert any("already exists" in warning for warning in second.warnings)
    assert second.draft_path and second.draft_path.endswith("draft.json")
    third = run_module.research(
        "alcohol_flush",
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=lambda url: (200, b"{}"),
        now=lambda: datetime(2026, 11, 14, 14, 0, tzinfo=timezone.utc),
        use_llm=False,
        overwrite=True,
    )
    assert third.draft_path == str(target) and target.stat().st_size > 2


def test_sources_nobody_cites_are_dropped_from_the_draft(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def with_extra_source(
        seed: Seed, acquisition: Acquisition, resolved: dict[str, ResolvedMarker]
    ) -> tuple[list[Source], list[Finding]]:
        extra = Source(
            id="pmid_999",
            name="Searched paper",
            url="https://pubmed.ncbi.nlm.nih.gov/999/",
            reference="Journal 2020",
            notes="Found by the literature search; no finding cites it.",
            pmid="999",
        )
        return [*fakes.sources(), extra], fakes.findings()

    monkeypatch.setattr(
        run_module.findings_module, "structured_findings", with_extra_source
    )
    record = research(folders, use_llm=False)
    assert record.error is None
    draft = json.loads((folders["drafts"] / "alcohol_flush.json").read_text("utf-8"))
    assert [s["id"] for s in draft["evidence"]["sources"]] == [
        "dbsnp_rs671",
        "pmid_2562960",
    ]


def test_an_allele_not_at_the_site_falls_back_without_failing_the_run(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def foreign_allele(
        seed: Seed, acquisition: Acquisition, resolved: dict[str, ResolvedMarker]
    ) -> tuple[list[Source], list[Finding]]:
        findings = fakes.findings()
        # On an A/T site, C is neither an allele nor the complement of one.
        findings[0] = findings[0].model_copy(update={"allele": "C"})
        return fakes.sources(), findings

    def palindromic(rsid: str, *, cache_dir: Path, fetch: Any) -> ResolvedMarker:
        return fakes.resolved()[rsid].model_copy(
            update={"reference_allele": "A", "alleles": ["A", "T"]}
        )

    monkeypatch.setattr(run_module.refsnp_module, "resolve", palindromic)
    monkeypatch.setattr(
        run_module.findings_module, "structured_findings", foreign_allele
    )
    monkeypatch.setattr(run_module.templates_module, "draft_entry", TEMPLATE_DRAFTER)
    record = research(folders, use_llm=False)
    assert record.error is None and record.draft_path
    step = next(s for s in record.steps if s.name == "studied_alleles rs671")
    assert step.status == "failed" and "neither at this site" in (step.detail or "")
    assert any("(A/T) are studied instead" in w for w in record.warnings)
    assert any("A/T or C/G pair" in w for w in record.warnings)


def test_runs_started_in_the_same_second_get_numbered_folders(
    folders: dict[str, Path],
) -> None:
    first = research(folders, use_llm=False)
    second = research(folders, use_llm=False)
    third = research(folders, use_llm=False, overwrite=True)
    assert first.run_id == "alcohol_flush-20261114T120000Z"
    assert second.run_id == "alcohol_flush-20261114T120000Z-2"
    assert third.run_id == "alcohol_flush-20261114T120000Z-3"
    for record in (first, second, third):
        assert record.error is None
        assert (folders["runs"] / record.run_id / "run.json").is_file()


def test_model_steps_are_skipped_after_the_run_deadline(
    folders: dict[str, Path],
) -> None:
    llm = fakes.client(fakes.FakeTransport([], 200))
    record = research(folders, llm=llm, deadline_seconds=0)
    assert record.error is None and record.drafter == "template"
    skipped = [step.name for step in record.steps if step.status == "skipped"]
    assert skipped == ["llm_findings", "draft_llm"]
    assert sum("passed its deadline" in w for w in record.warnings) == 2
    assert llm.calls == 0


def test_model_calls_of_the_findings_step_are_recorded_when_drafting_is_skipped(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding: the deadline skipped draft_llm, and run.json said the
    model was never called although llm_findings had asked it twice."""

    def two_calls(*args: Any, llm: Any, **kwargs: Any) -> list[Finding]:
        llm.calls += 2
        return []

    past_deadline = run_module.Run.past_deadline

    def deadline_at_draft(self: Any, name: str) -> bool:
        if name == "draft_llm":
            self.deadline = self.clock - 1
        return past_deadline(self, name)

    monkeypatch.setattr(run_module.findings_module, "llm_findings", two_calls)
    monkeypatch.setattr(run_module.Run, "past_deadline", deadline_at_draft)
    llm = fakes.client(fakes.FakeTransport([], 200))
    record = research(folders, llm=llm)
    assert record.error is None and record.drafter == "template"
    assert [s.name for s in record.steps if s.status == "skipped"] == ["draft_llm"]
    assert record.llm is not None and record.llm.calls == 2
    assert record.llm.prompt_version is not None
    saved = json.loads((folders["runs"] / record.run_id / "run.json").read_text())
    assert saved["llm"]["calls"] == 2


def test_a_run_has_no_deadline_unless_one_is_asked_for(
    folders: dict[str, Path],
) -> None:
    assert run_module.RUN_DEADLINE_SECONDS is None
    record = research(folders, llm=fakes.client(fakes.FakeTransport([], 200)))
    assert record.drafter == "llm"
    assert not any("deadline" in warning for warning in record.warnings)
    assert record.llm is not None and record.llm.exchanges == []
