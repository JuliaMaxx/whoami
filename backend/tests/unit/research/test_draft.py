"""The model drafter against recorded replies: validation, one retry, the guards
against invented markers and evidence, and the prompt files. No network."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import Allele, DecisionTable, TraitEntry
from backend.services.research import draft
from backend.services.research import run as run_module
from backend.services.research.checks import check_entry, has_errors
from backend.services.research.llm import LLMError
from backend.services.research.templates import plan_entry
from backend.services.research.types import (
    Acquisition,
    DraftContent,
    DraftMeaning,
    ResolvedMarker,
    Seed,
)

from . import fakes

ROOT = Path(__file__).resolve().parents[4]
PROMPTS = ROOT / "curation" / "prompts"
FIXTURE = ROOT / "backend/tests/fixtures/research/llm-draft-alcohol_flush.json"


def recorded_reply() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def drafted(transport: fakes.FakeTransport) -> TraitEntry:
    provenance = fakes.provenance().model_copy(
        update={"prompt_version": draft.prompt_version(PROMPTS)}
    )
    return draft.draft_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        fakes.findings(),
        fakes.documents(),
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
        provenance=provenance,
    )


def user_prompt(transport: fakes.FakeTransport, index: int) -> str:
    content: str = transport.requests[index]["messages"][1]["content"]
    return content


def test_schema_file_is_in_sync_with_draft_content() -> None:
    saved = json.loads((PROMPTS / "draft-entry.schema.json").read_text("utf-8"))
    assert saved == DraftContent.model_json_schema()


def test_prompt_files_exist_and_the_version_follows_their_content(
    tmp_path: Path,
) -> None:
    for name in (
        "draft-entry.system.md",
        "draft-entry.user.md",
        "draft-entry.schema.json",
        "README.md",
    ):
        assert (PROMPTS / name).is_file(), name
    version = draft.prompt_version(PROMPTS)
    assert len(version) == 12 and int(version, 16) >= 0
    copy = tmp_path / "prompts"
    shutil.copytree(PROMPTS, copy)
    assert draft.prompt_version(copy) == version
    system = copy / "draft-entry.system.md"
    system.write_text(system.read_text("utf-8") + "\nOne more rule.\n", "utf-8")
    assert draft.prompt_version(copy) != version


def test_recorded_reply_becomes_a_valid_checked_entry() -> None:
    assert "_meta" in recorded_reply(), "the fixture note travels as _meta"
    transport = fakes.FakeTransport([(200, recorded_reply())])
    entry = drafted(transport)
    assert entry.id == "alcohol_flush" and entry.provenance.method == "pipeline"
    assert entry.provenance.prompt_version == draft.prompt_version(PROMPTS)
    assert isinstance(entry.interpretation, DecisionTable)
    assert set(entry.interpretation.outcomes) == {
        "no_copies",
        "one_copy",
        "two_copies",
        "unavailable",
    }
    assert entry.markers[0].placements == fakes.resolved()["rs671"].placements
    assert [s.id for s in entry.evidence.sources] == ["dbsnp_rs671", "pmid_2562960"]
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not has_errors(results), [r.message for r in results if r.level == "error"]
    assert not [r for r in results if r.name == "length_target"], [
        r.message for r in results if r.name == "length_target"
    ]
    [request] = transport.requests
    system = (PROMPTS / "draft-entry.system.md").read_text("utf-8")
    assert request["messages"][0]["content"] == system
    assert request["response_format"] == {"type": "json_object"}
    user = user_prompt(transport, 0)
    assert "{{" not in user, "every placeholder is filled"
    assert "Alcohol Flush Reaction" in user and "alcohol flushing" in user
    assert "rs671 in ALDH2: studied alleles G and A" in user
    assert "genotypes to cover: GG, AG, AA" in user
    assert 'GG -> "no_copies" (tone less_likely)' in user
    assert 'AG -> "one_copy" (tone likely)' in user and "dominant" in user
    assert '"id": "f1"' in user and "the inactive ALDH2 allele is dominant" in user
    assert "Genotypes for aldehyde dehydrogenase deficiency" in user
    assert '"required":' in user and '"title":"DraftContent"' not in user, "compact"
    assert request["max_tokens"] == draft.DRAFT_MAX_TOKENS


def test_an_invalid_reply_is_retried_once_with_the_error_text() -> None:
    broken = recorded_reply()
    broken["genotype_meanings"] = [
        meaning
        for meaning in broken["genotype_meanings"]
        if meaning["genotype"] != "AG"
    ]
    transport = fakes.FakeTransport([(200, broken), (200, recorded_reply())])
    entry = drafted(transport)
    assert entry.marker("rs671") is not None
    assert len(transport.requests) == 2
    first, second = user_prompt(transport, 0), user_prompt(transport, 1)
    assert second.startswith(first), "the same prompt, with the error appended"
    assert "Correction needed" in second
    assert "genotype meanings must cover exactly ['AA', 'AG', 'GG']" in second


def test_two_invalid_replies_raise_draft_error() -> None:
    broken = recorded_reply()
    del broken["limitations"]
    broken["simple_summary"] = ""
    transport = fakes.FakeTransport([(200, broken), (200, broken)])
    with pytest.raises(draft.DraftError, match="failed validation twice") as failure:
        drafted(transport)
    assert "limitations: Field required" in str(failure.value)
    assert len(transport.requests) == 2
    assert "simple_summary: String should have at least 1 character" in user_prompt(
        transport, 1
    )


def test_a_reply_that_adds_a_marker_or_evidence_is_rejected() -> None:
    foreign = recorded_reply()
    foreign["genotype_meanings"].append(
        {
            "rsid": "rs999",
            "genotype": "CT",
            "meaning": "Made up.",
            "effect": "None",
            "outcome": None,
        }
    )
    transport = fakes.FakeTransport([(200, foreign), (200, recorded_reply())])
    drafted(transport)
    assert len(transport.requests) == 2
    assert "genotype_meanings[3] names rs999" in user_prompt(transport, 1)
    assert "do not add markers" in user_prompt(transport, 1)

    summaries = recorded_reply()
    summaries["marker_summaries"]["rs999"] = "A marker the model made up."
    transport = fakes.FakeTransport([(200, summaries), (200, summaries)])
    with pytest.raises(draft.DraftError, match="marker_summaries names rs999"):
        drafted(transport)

    primary = recorded_reply()
    primary["primary_marker"] = "rs999"
    transport = fakes.FakeTransport([(200, primary), (200, primary)])
    with pytest.raises(draft.DraftError, match="primary_marker names rs999"):
        drafted(transport)

    cited = recorded_reply()
    cited["simple"][0]["finding_ids"] = ["f1", "f9"]
    transport = fakes.FakeTransport([(200, cited), (200, cited)])
    with pytest.raises(draft.DraftError, match=r"simple\[0\] cites unknown finding"):
        drafted(transport)


def test_transport_errors_are_not_retried() -> None:
    transport = fakes.FakeTransport([(200, "no json here"), (200, recorded_reply())])
    with pytest.raises(LLMError):
        drafted(transport)
    assert len(transport.requests) == 1


def test_user_prompt_lists_markers_findings_excerpts_and_the_plan() -> None:
    template = (PROMPTS / "draft-entry.user.md").read_text("utf-8")
    findings = fakes.findings()
    text = draft.render_user_prompt(
        template,
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        findings,
        fakes.documents(),
        schema='{"title": "DraftContent"}',
    )
    # f2 is context while f1 supports: only the evidence goes to the model
    assert "findings about it: f1" in text and "f1, f2" not in text
    assert '"id": "f2"' not in text and '"id": "f1"' in text
    assert "- pmid_2562960: Crabb et al. 1989; Journal of Clinical" in text
    assert "pmid-2562960" in text and "liver samples from Japanese subjects" in text
    assert text.rstrip().endswith('{"title": "DraftContent"}\n```')
    with pytest.raises(draft.DraftError, match="placeholders"):
        draft.render_user_prompt(
            "{{trait_name}} {{nope}}",
            fakes.seed(),
            fakes.resolved(),
            {"rs671": ["G", "A"]},
            fakes.sources(),
            findings,
            [],
            schema="{}",
        )
    findings[0] = findings[0].model_copy(update={"allele": None})
    text = draft.render_user_prompt(
        template,
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        findings,
        [],
        schema="{}",
    )
    assert '"educational"' in text and "primary_marker: null" in text
    assert "No paper text was fetched." in text


def fake_acquire(seed: Seed, *, destination: Path, fetch: Any, limit: int) -> Any:
    return Acquisition(documents=fakes.documents())


def fake_resolve(rsid: str, *, cache_dir: Path, fetch: Any) -> ResolvedMarker:
    return fakes.resolved()[rsid]


def fake_structured(seed: Seed, acquisition: Any, resolved: Any) -> Any:
    return fakes.sources(), fakes.findings()


def test_the_orchestrator_drives_both_real_drafters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``run.research`` with the acquisition faked and the two drafters real:
    a valid reply is the draft; two invalid ones fall back to the template."""
    monkeypatch.setattr(run_module.acquire_module, "acquire", fake_acquire)
    monkeypatch.setattr(run_module.refsnp_module, "resolve", fake_resolve)
    monkeypatch.setattr(
        run_module.findings_module, "structured_findings", fake_structured
    )
    monkeypatch.setattr(run_module.findings_module, "llm_findings", lambda *a, **k: [])
    folders: dict[str, Any] = {
        "runs_dir": tmp_path / "runs",
        "drafts_dir": tmp_path / "drafts",
        "cache_dir": tmp_path / "cache",
        "prompts_dir": PROMPTS,
        "fetch": lambda url: (200, b"{}"),
        "overwrite": True,
    }
    target = tmp_path / "drafts" / "alcohol_flush.json"

    transport = fakes.FakeTransport([(200, recorded_reply())])
    record = run_module.research(
        "Alcohol flushing",
        llm=fakes.client(transport),
        now=lambda: datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc),
        **folders,
    )
    assert record.error is None and record.drafter == "llm"
    assert record.llm is not None and record.llm.calls == 1
    assert record.llm.prompt_version == draft.prompt_version(PROMPTS)
    assert not [check for check in record.checks if check.level == "error"]
    entry = TraitEntry.model_validate(json.loads(target.read_text("utf-8")))
    assert entry.provenance.prompt_version == record.llm.prompt_version
    assert "acetaldehyde" in entry.keywords, "the model's draft was kept"
    assert (tmp_path / "runs" / record.run_id / "llm" / "001-request.json").is_file()

    broken = recorded_reply()
    del broken["limitations"]
    transport = fakes.FakeTransport([(200, broken), (200, broken)])
    record = run_module.research(
        "Alcohol flushing",
        llm=fakes.client(transport),
        now=lambda: datetime(2026, 11, 15, 13, 0, tzinfo=timezone.utc),
        **folders,
    )
    assert record.error is None and record.drafter == "template"
    failed = next(step for step in record.steps if step.name == "draft_llm")
    assert failed.status == "failed"
    assert "DraftError: the model's draft failed validation twice" in (
        failed.detail or ""
    )
    assert record.llm is not None and record.llm.calls == 2
    assert not [check for check in record.checks if check.level == "error"]
    entry = TraitEntry.model_validate(json.loads(target.read_text("utf-8")))
    assert entry.provenance.prompt_version is None, "no prompt wrote this draft"
    assert entry.interpretation.outcomes["one_copy"].headline == (
        "You carry one copy of the reported A allele at rs671."
    )


def test_a_reply_that_changes_the_decision_logic_is_rejected() -> None:
    inverted = recorded_reply()
    for rule in inverted["rules"]:
        rule["outcome"] = {"GG": "two_copies", "AA": "no_copies"}.get(
            rule["genotype"], rule["outcome"]
        )
    for meaning in inverted["genotype_meanings"]:
        meaning["outcome"] = {"GG": "two_copies", "AA": "no_copies"}.get(
            meaning["genotype"], meaning["outcome"]
        )
    transport = fakes.FakeTransport([(200, inverted), (200, recorded_reply())])
    entry = drafted(transport)
    assert isinstance(entry.interpretation, DecisionTable)
    assert entry.interpretation.outcome_for("GG") == "no_copies"
    assert "rules are" in user_prompt(transport, 1)

    tones = recorded_reply()
    for outcome in tones["outcomes"]:
        if outcome["key"] == "no_copies":
            outcome["tone"] = "likely"
    transport = fakes.FakeTransport([(200, tones), (200, tones)])
    with pytest.raises(draft.DraftError, match="outcomes are"):
        drafted(transport)

    educational = recorded_reply()
    educational["strategy"] = "educational"
    transport = fakes.FakeTransport([(200, educational), (200, educational)])
    with pytest.raises(draft.DraftError, match='the plan says "decision_table"'):
        drafted(transport)


def test_a_context_marker_meaning_with_an_outcome_is_rejected() -> None:
    """Review probe: a second marker's meanings carried outcome keys the model
    chose, and the evaluator reported them as agreeing or disagreeing."""
    seed = fakes.seed()
    resolved = fakes.resolved()
    resolved["rs1229984"] = ResolvedMarker(
        rsid="rs1229984",
        gene="ADH1B",
        reference_allele="C",
        alleles=["C", "T"],
        placements=resolved["rs671"].placements,
        url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/1229984",
    )
    alleles: dict[str, list[Allele]] = {"rs671": ["G", "A"], "rs1229984": ["C", "T"]}
    content = fakes.content()
    content.genotype_meanings += [
        DraftMeaning(
            rsid="rs1229984",
            genotype=g,
            meaning="Context.",
            effect="Context",
            outcome=o,
        )
        for g, o in (("CC", "two_copies"), ("CT", "one_copy"), ("TT", "no_copies"))
    ]
    plan = plan_entry(seed, resolved, alleles, fakes.findings())
    with pytest.raises(ValueError, match="rs1229984 has outcome"):
        draft.guard_plan(content, plan, alleles)
    for meaning in content.genotype_meanings[3:]:
        meaning.outcome = None
    draft.guard_plan(content, plan, alleles)
    educational = fakes.content()
    educational.strategy = "educational"
    educational.primary_marker = None
    educational.rules = []
    educational.outcomes = [
        fakes.outcome("educational", "uncertain", "Educational", "no copy")
    ]
    no_support = [f.model_copy(update={"support": "context"}) for f in fakes.findings()]
    plan = plan_entry(seed, resolved, alleles, no_support)
    with pytest.raises(ValueError, match="rs671 has outcome"):
        draft.guard_plan(educational, plan, alleles)


def test_a_slot_that_breaks_a_wording_rule_gets_the_template_text() -> None:
    """Both finished model drafts of the caffeine runs failed the checks on
    "probability" in a summary and an outcome without "included research"."""
    reply = recorded_reply()
    reply["model_limit_summary"] = "The probability of flushing is not modelled."
    outcome = reply["outcomes"][0]
    outcome["headline_tooltip"] = outcome["card_tooltip"] = "Flushing is common."
    outcome["outcome_summary"] = "People with this genotype often flush."
    notes: list[str] = []
    provenance = fakes.provenance().model_copy(
        update={"prompt_version": draft.prompt_version(PROMPTS)}
    )
    entry = draft.draft_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        fakes.findings(),
        fakes.documents(),
        llm=fakes.client(fakes.FakeTransport([(200, reply)])),
        prompts_dir=PROMPTS,
        provenance=provenance,
        notes=notes,
    )
    assert "probability" not in entry.texts.model_limit_summary
    repaired = entry.interpretation.outcomes[outcome["key"]]
    assert "included" in repaired.outcome_summary + repaired.headline_tooltip
    assert len(notes) == 2 and all("replaced by the template" in n for n in notes)
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not has_errors(results), [r.message for r in results if r.level == "error"]
