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
    rated: Any = None,
) -> TraitEntry:
    return assemble_entry(
        seed, resolved, alleles, sources, findings, fakes.content(), provenance  # type: ignore[arg-type]
    )


def fake_llm_draft(
    *args: Any,
    llm: Any,
    prompts_dir: Path,
    provenance: Provenance,
    **kwargs: Any,
) -> TraitEntry:
    seed, resolved, alleles, sources, findings = args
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
    """A run of the fake seed (not the trait in ``curation/seeds.json``)."""
    kwargs.setdefault("seed", fakes.seed())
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


def test_an_effect_without_results_is_refused_before_any_request(
    folders: dict[str, Path],
) -> None:
    """An old seed (``means`` and ``inheritance``) still loads, but drafting
    needs a result for each genotype."""
    from backend.services.research.types import Effect

    old = Effect(
        rsid="rs671",
        allele="A",
        means="flush after drinking alcohol",
        inheritance="dominant",
        pmid="2562960",
    )
    asked: list[str] = []
    record = run_module.research(
        "Alcohol flushing",
        seed=fakes.seed().model_copy(update={"effect": old}),
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=lambda url: asked.append(url) or (200, b"{}"),  # type: ignore[func-returns-value]
        use_llm=False,
        now=lambda: NOW,
    )
    assert record.error is not None
    assert "enter a result for each genotype" in record.error
    assert record.draft_path is None and asked == []


def test_the_sentence_scan_gives_a_decision_table_without_a_model(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    sentence = (
        "Carriers of the rs671 A allele reported alcohol flushing after a "
        "single drink in this cohort."
    )
    document = fakes.documents()[0].model_copy(update={"abstract": sentence})

    def acquire_with_sentence(**kwargs: Any) -> Acquisition:
        (kwargs["destination"] / "responses").mkdir(exist_ok=True)
        return Acquisition(documents=[document])

    def context_only(*args: Any) -> tuple[list[Source], list[Finding]]:
        return fakes.sources(), [fakes.findings()[1]]  # the dbSNP context finding

    monkeypatch.setattr(
        run_module.acquire_module,
        "acquire",
        lambda seed, **kwargs: acquire_with_sentence(**kwargs),
    )
    monkeypatch.setattr(run_module.findings_module, "structured_findings", context_only)
    monkeypatch.setattr(run_module.templates_module, "draft_entry", TEMPLATE_DRAFTER)
    record = research(folders, use_llm=False)
    assert record.error is None
    draft = json.loads(Path(record.draft_path).read_text(encoding="utf-8"))
    assert draft["interpretation"]["strategy"] == "decision_table"
    findings = draft["evidence"]["findings"]
    [scanned] = [f for f in findings if "sentence scan" in f["locator"]]
    assert scanned["allele"] == "A" and scanned["quote"] == sentence
    [declared] = [f for f in findings if f["locator"] == "Curator declaration"]
    assert declared["source_id"] == "pmid_2562960" and declared["allele"] == "A"
    two = draft["interpretation"]["outcomes"]["two_copies"]
    assert two["finding_ids"] == [declared["id"], scanned["id"]], "declaration first"
    assert (two["label"], two["headline"]) == ("Flushes", "Your result: Flushes.")
    assert not [c for c in record.checks if c.level == "error"], record.checks

    # Without a declaration the same evidence gives an educational entry.
    bare = fakes.seed().model_copy(update={"effect": None})
    record = research(folders, use_llm=False, seed=bare, overwrite=True)
    draft = json.loads(Path(record.draft_path).read_text(encoding="utf-8"))
    assert draft["interpretation"]["strategy"] == "educational"
    assert any("declares no effect" in w for w in record.warnings)
    assert any(s.kind == "effect" for s in record.suggestions)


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
        "sentence_findings",
        "suggestions",
        "studied_alleles rs671",
        "draft_template",
        "checks",
    ]
    assert all(step.status == "ok" for step in record.steps)
    run_dir = folders["runs"] / record.run_id
    inputs = json.loads((run_dir / "inputs.json").read_text(encoding="utf-8"))
    assert inputs["seed"]["trait_id"] == "alcohol_flush" and inputs["limit"] == 20
    saved = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert saved["drafter"] == "template" and saved["completed_at"]
    draft = TraitEntry.model_validate(
        json.loads(
            (folders["drafts"] / "pipeline" / "alcohol_flush.json").read_text("utf-8")
        )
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
    # The model no longer reads papers: the draft is its only call.
    assert "llm_findings" not in [step.name for step in record.steps]
    draft = json.loads(
        (folders["drafts"] / "pipeline" / "alcohol_flush.json").read_text("utf-8")
    )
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
    assert first.researched, "every search was made: the run can be redrafted"
    target = folders["drafts"] / "pipeline" / "alcohol_flush.json"
    # A curator's edited pipeline draft (only a readable one is ever replaced).
    edited = json.dumps({"provenance": {"method": "pipeline"}})
    target.write_text(edited, encoding="utf-8")
    later = datetime(2026, 11, 14, 13, 0, tzinfo=timezone.utc)
    second = run_module.research(
        "alcohol_flush",
        seed=fakes.seed(),
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=lambda url: (200, b"{}"),
        now=lambda: later,
        use_llm=False,
    )
    assert first.run_id != second.run_id
    assert target.read_text(encoding="utf-8") == edited
    assert any("already exists" in warning for warning in second.warnings)
    assert second.draft_path and second.draft_path.endswith("draft.json")
    third = run_module.research(
        "alcohol_flush",
        seed=fakes.seed(),
        runs_dir=folders["runs"],
        drafts_dir=folders["drafts"],
        cache_dir=folders["cache"],
        prompts_dir=folders["prompts"],
        fetch=lambda url: (200, b"{}"),
        now=lambda: datetime(2026, 11, 14, 14, 0, tzinfo=timezone.utc),
        use_llm=False,
        overwrite=True,
    )
    assert third.draft_path == str(target)
    assert target.stat().st_size > len(edited)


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
    draft = json.loads(
        (folders["drafts"] / "pipeline" / "alcohol_flush.json").read_text("utf-8")
    )
    assert [s["id"] for s in draft["evidence"]["sources"]] == [
        "dbsnp_rs671",
        "pmid_2562960",
    ]


def test_an_allele_not_at_the_site_falls_back_without_failing_the_run(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def palindromic(rsid: str, *, cache_dir: Path, fetch: Any) -> ResolvedMarker:
        return fakes.resolved()[rsid].model_copy(
            update={"reference_allele": "A", "alleles": ["A", "T"]}
        )

    monkeypatch.setattr(run_module.refsnp_module, "resolve", palindromic)
    monkeypatch.setattr(run_module.templates_module, "draft_entry", TEMPLATE_DRAFTER)
    # On an A/T site, the declared C is neither an allele nor the complement of one.
    foreign = fakes.effect().model_copy(update={"allele": "C"})
    seed = fakes.seed().model_copy(update={"effect": foreign})
    record = research(folders, use_llm=False, seed=seed)
    assert record.error is None and record.draft_path
    names = [check.name for check in record.checks]
    assert "effect_allele_not_at_site" in names
    assert any("is not on the studied pair A/T" in w for w in record.warnings)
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
    assert skipped == ["draft_llm"]
    assert sum("passed its deadline" in w for w in record.warnings) == 1
    assert llm.calls == 0


def test_a_run_has_no_deadline_unless_one_is_asked_for(
    folders: dict[str, Path],
) -> None:
    assert run_module.RUN_DEADLINE_SECONDS is None
    record = research(folders, llm=fakes.client(fakes.FakeTransport([], 200)))
    assert record.drafter == "llm"
    assert not any("deadline" in warning for warning in record.warnings)
    assert record.llm is not None and record.llm.exchanges == []


def test_markers_come_from_the_seed_only() -> None:
    seed = Seed(
        trait_id="t", name="T", category="health", rsids=["rs762551", "rs762551"]
    )
    assert run_module.candidate_rsids(seed) == ["rs762551"]
    assert run_module.candidate_rsids(seed.model_copy(update={"rsids": []})) == []


def test_a_seed_without_markers_fails_before_any_request(tmp_path: Path) -> None:
    asked: list[str] = []

    def fetch(url: str) -> tuple[int, bytes]:
        asked.append(url)
        return 404, b""

    bare = Seed(trait_id="t", name="Some trait", category="health")
    record = run_module.research(
        bare.name,
        seed=bare,
        runs_dir=tmp_path / "runs",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "cache",
        fetch=fetch,
        use_llm=False,
    )
    assert record.error and "run Discover" in record.error
    assert asked == [] and record.draft_path is None
    assert (tmp_path / "runs" / record.run_id / "run.json").is_file()

    # From the curator a failed run leaves no folder behind.
    record = run_module.research(
        bare.name,
        seed=bare,
        runs_dir=tmp_path / "runs",
        drafts_dir=tmp_path / "drafts",
        cache_dir=tmp_path / "cache",
        fetch=fetch,
        use_llm=False,
        keep="finished",
    )
    assert record.error and not (tmp_path / "runs" / record.run_id).exists()


def test_discover_runs_the_findings_and_offers_effects_without_a_draft(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def discover_acquire(seed: Seed, **kwargs: Any) -> Acquisition:
        (kwargs["destination"] / "responses").mkdir(exist_ok=True)
        return Acquisition(documents=fakes.documents())

    monkeypatch.setattr(run_module.acquire_module, "acquire", discover_acquire)
    bare = fakes.seed().model_copy(update={"effect": None})
    record = research(folders, use_llm=False, seed=bare, discover=True)
    assert record.error is None and record.draft_path is None
    names = [step.name for step in record.steps]
    assert names == [
        "acquire",
        "resolve rs671",
        "findings",
        "sentence_findings",
        "suggestions",
    ]
    [effect] = [s for s in record.suggestions if s.kind == "effect"]
    assert (effect.rsid, effect.letter, effect.pmid) == ("rs671", "A", "2562960")
    assert (
        not list(folders["drafts"].glob("*.json"))
        if folders["drafts"].exists()
        else True
    )
