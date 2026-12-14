"""The model drafter against recorded replies: the friendly texts laid over
the template's draft, the sentence checks that drop what breaks a rule, the
plan the reply cannot change, and the prompt files. No network."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import Allele, DecisionTable, Finding, TraitEntry
from backend.services.research import draft
from backend.services.research import run as run_module
from backend.services.research.checks import check_entry, has_errors
from backend.services.research.llm import LLMError
from backend.services.research.templates import plan_entry
from backend.services.research.types import (
    Acquisition,
    Background,
    DraftProse,
    ResolvedMarker,
    Seed,
)

from . import fakes

ROOT = Path(__file__).resolve().parents[4]
PROMPTS = ROOT / "curation" / "prompts"
FIXTURE = ROOT / "backend/tests/fixtures/research/llm-draft-alcohol_flush-prose.json"
ALLELES: dict[str, list[Allele]] = {"rs671": ["G", "A"]}
SNIPPET = Finding(
    id="f9",
    source_id="pmid_2562960",
    statement="We found that the inactive ALDH2 allele is dominant in liver samples "
    "from Japanese subjects.",
    quote="We found that the inactive ALDH2 allele is dominant in liver samples "
    "from Japanese subjects.",
    locator="Abstract (snippet)",
    support="context",
)


def recorded_reply() -> dict[str, Any]:
    """A reply in the DraftProse shape the prompt asks for."""
    data: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def drafted(
    reply: Any,
    seed: Seed | None = None,
    notes: list[str] | None = None,
    tally: dict[str, int] | None = None,
) -> TraitEntry:
    transport = reply if isinstance(reply, fakes.FakeTransport) else None
    # A second, empty reply answers the headline re-ask: built headlines stay.
    transport = transport or fakes.FakeTransport([(200, reply), (200, {})])
    return draft.draft_entry(
        seed or fakes.seed(),
        fakes.resolved(),
        ALLELES,
        fakes.sources(),
        [*fakes.findings(), SNIPPET],
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
        provenance=fakes.provenance().model_copy(
            update={"prompt_version": draft.prompt_version(PROMPTS)}
        ),
        snippet_ids=["f9"],
        notes=notes,
        tally=tally,
    )


def template() -> TraitEntry:
    from backend.services.research.templates import draft_entry

    return draft_entry(
        fakes.seed(),
        fakes.resolved(),
        ALLELES,
        fakes.sources(),
        [*fakes.findings(), SNIPPET],
        provenance=fakes.provenance(),
    )


def test_schema_file_is_in_sync_with_draft_prose() -> None:
    saved = json.loads((PROMPTS / "draft-entry.schema.json").read_text("utf-8"))
    assert saved == DraftProse.model_json_schema()
    for decided in ("strategy", "rules", "evidence_level", "keywords", "limitations"):
        assert decided not in saved["properties"], decided
    outcome = saved["$defs"]["OutcomeProse"]["properties"]
    assert set(outcome) == {"headline", "headline_tooltip", "outcome_summary"}
    assert "finding_ids" not in json.dumps(saved), "the model cites nothing"


def test_the_schema_asks_for_the_plan_keys_and_only_missing_headlines() -> None:
    base = draft.compact_schema((PROMPTS / draft.SCHEMA).read_text("utf-8"))
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    schema = draft.prose_schema(base, plan, fakes.resolved())
    outcomes = schema["properties"]["outcomes"]
    assert outcomes["required"] == ["no_copies", "one_copy", "two_copies"]
    assert outcomes["additionalProperties"] is False
    assert outcomes["properties"]["one_copy"]["required"] == [
        "headline",
        "headline_tooltip",
        "outcome_summary",
    ]
    assert schema["properties"]["marker_summaries"]["required"] == ["rs671"]
    typed = fakes.results().model_copy(
        update={
            "two_copies": fakes.results().two_copies.model_copy(
                update={"headline": "Alcohol makes your face red"}
            )
        }
    )
    seed = fakes.seed().model_copy(
        update={"effect": fakes.effect().model_copy(update={"results": typed})}
    )
    plan = plan_entry(seed, fakes.resolved(), ALLELES, fakes.findings())
    fixed = draft.prose_schema(base, plan, fakes.resolved())["properties"]["outcomes"]
    assert "headline" not in fixed["properties"]["two_copies"]["properties"]
    bare = fakes.seed().model_copy(update={"effect": None})
    plan = plan_entry(bare, fakes.resolved(), ALLELES, fakes.findings())
    schema = draft.prose_schema(base, plan, fakes.resolved())
    assert schema["properties"]["outcomes"]["required"] == ["educational"]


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
    system = (PROMPTS / "draft-entry.system.md").read_text("utf-8")
    assert len(system.split()) < 900, "a prompt a local model can follow"
    assert "Early riser" in system, "a style example of a made-up trait"
    version = draft.prompt_version(PROMPTS)
    copy = tmp_path / "prompts"
    shutil.copytree(PROMPTS, copy)
    assert draft.prompt_version(copy) == version
    changed = copy / "draft-entry.system.md"
    changed.write_text(changed.read_text("utf-8") + "\nOne more rule.\n", "utf-8")
    assert draft.prompt_version(copy) != version


def test_the_prompt_gives_the_facts_results_paper_and_snippets() -> None:
    transport = fakes.FakeTransport([(200, recorded_reply())])
    drafted(transport)
    [request] = transport.requests
    user: str = request["messages"][1]["content"]
    assert "{{" not in user, "every placeholder is filled"
    assert "- Gene: ALDH2" in user and "- Marker: rs671, alleles G and A" in user
    assert "- no_copies, GG (no copy of A): No flush" in user
    assert "- one_copy, AG (one copy of A): Flushes, the same result as AA" in user
    assert "Crabb et al. 1989" in user, "the effect's paper"
    assert "1. We found that the inactive ALDH2 allele is dominant" in user
    assert "finding_ids" not in user and '"f1"' not in user, "no ids to cite"
    assert request["options"]["num_predict"] == draft.DRAFT_MAX_TOKENS


def test_the_prompt_gives_the_gene_and_everyday_background() -> None:
    def render(found: Background | None) -> str:
        return draft.render_user_prompt(
            "{{genes}}\n--\n{{everyday}}",
            fakes.seed(),
            fakes.resolved(),
            {"rs671": ["G", "A"]},
            fakes.sources(),
            [],
            [],
            schema="{}",
            background=found,
        )

    found = Background(genes={"ALDH2": "Clears acetaldehyde."}, everyday="Red face.")
    assert render(found) == "- ALDH2: Clears acetaldehyde.\n--\nRed face."
    assert render(None) == "None found.\n--\nNone found."


def test_recorded_reply_becomes_a_valid_checked_entry() -> None:
    body = {k: v for k, v in recorded_reply().items() if k != "_meta"}
    DraftProse.model_validate(body)
    notes: list[str] = []
    tally: dict[str, int] = {}
    entry = drafted(recorded_reply(), notes=notes, tally=tally)
    assert entry.provenance.prompt_version == draft.prompt_version(PROMPTS)
    assert entry.texts.description.startswith("Some people's faces turn red")
    assert entry.texts.layers.genetic[0].title == "How your copies decide it"
    for _, section in entry.sections():
        assert section.finding_ids == ["f9"], "sections cite the snippets"
    table = entry.interpretation
    assert isinstance(table, DecisionTable)
    one = table.outcomes["one_copy"]
    assert one.label == "Flushes" and one.tone == "likely"
    assert one.headline == "Your face probably flushes after a drink of alcohol."
    # No declaration or GWAS hit among these findings: the template's citation.
    assert one.finding_ids == ["f1"]
    meanings = {m.genotype: m.meaning for m in entry.markers[0].genotype_meanings}
    assert meanings["AG"] == (
        "One copy of the A allele: Your face probably flushes after a drink of "
        "alcohol."
    )
    assert entry.limitations == template().limitations, "limitations are the code's"
    assert tally == {"slots_model": 30}, tally
    assert notes == [
        "model text kept in 30 of 30 slots; 0 fell back to the template; "
        "sentences dropped: none"
    ]
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not has_errors(results), [r.message for r in results if r.level == "error"]


def test_results_cite_the_declaration_then_the_gwas_hit() -> None:
    declared = Finding(
        id="f3",
        source_id="pmid_2562960",
        statement="Curator-declared effect: allele A of rs671.",
        locator="Curator declaration",
        support="supports",
        rsid="rs671",
        allele="A",
    )
    hit = Finding(
        id="f4",
        source_id="pmid_2562960",
        statement="In the GWAS Catalog, the A allele of rs671 is linked to flushing.",
        locator="GWAS Catalog association 1",
        support="supports",
        rsid="rs671",
        allele="A",
    )
    findings = [*fakes.findings(), hit, declared]
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, findings)
    assert draft._result_citations(plan, findings) == ["f3", "f4"]


def test_a_reply_with_no_text_or_no_json_falls_back() -> None:
    with pytest.raises(draft.DraftError, match="no usable text"):
        drafted({"strategy": "decision_table"})
    transport = fakes.FakeTransport([(200, "no json here"), (200, recorded_reply())])
    with pytest.raises(LLMError):
        drafted(transport)
    assert len(transport.requests) == 1, "never retried"


def cleaner(
    plan_seed: Seed | None = None, snippets: list[Finding] | None = None
) -> draft.Cleaner:
    seed = plan_seed or fakes.seed()
    plan = plan_entry(seed, fakes.resolved(), ALLELES, fakes.findings())
    return draft.Cleaner(plan, snippets or [SNIPPET], {}, seed.name)


def test_each_drop_rule_on_one_sentence() -> None:
    check = cleaner()
    assert check.problem("Most people flush 3 times.", "result", "Flushes") == "numbers"
    assert check.problem("About half of people flush.", "summary", None) == "numbers"
    assert check.problem("ALDH2 and rs671 are names.", "summary", None) is None
    assert (
        check.problem("Your face may turn red after alcohol.", "result", None) is None
    )
    assert check.problem("In 1989 the study ran.", "section", None) == "numbers"
    sourced = cleaner(
        snippets=[SNIPPET.model_copy(update={"quote": "In 1989 a study."})]
    )
    assert sourced.problem("In 1989 the study ran.", "section", None) is None
    for advice in (
        "You should avoid alcohol.",
        "Ask your doctor first.",
        "Take a lower dose.",
        "This medicine helps.",
        "Slow processors might need to limit their intake.",  # qwen2.5, Stage 4
        "Fast processors might be able to enjoy more without the effects.",
        "You may want to avoid coffee late in the day.",
        "People like you often cut back on caffeine.",
    ):
        assert check.problem(advice, "result", "Flushes") == "advice", advice
    # Another result's label but not its own: the wrong direction.
    assert (
        check.problem("Unlike people who flush, you stay calm.", "result", "No flush")
        is None
    ), '"flush" is not the label "Flushes"'
    assert check.problem("You probably have no flush.", "result", "Flushes") == (
        "direction"
    )
    assert (
        check.problem("Your face flushes, unlike no flush.", "result", "Flushes")
        is None
    )
    # Under a recessive reading, one copy is never "intermediate".
    slow = fakes.effect().model_copy(
        update={"results": fakes.results("Slow", "Slow", "Fast")}
    )
    recessive = cleaner(fakes.seed().model_copy(update={"effect": slow}))
    assert recessive.problem(
        "With one copy your speed is intermediate.", "result", "Slow"
    ) == ("direction")
    assert recessive.problem("You break it down slowly.", "result", "Slow") is None
    unclear = fakes.effect().model_copy(
        update={"results": fakes.results("Non-taster", "Medium taster", "Taster")}
    )
    medium = cleaner(fakes.seed().model_copy(update={"effect": unclear}))
    assert medium.problem("You are a medium taster.", "result", "Medium taster") is None
    assert medium.problem("You are a non-taster.", "result", "Taster") == "direction"


def test_a_repeat_counts_without_case_or_punctuation_and_when_contained() -> None:
    """The 2026-11-17 caffeine run wrote one sentence, then the same with
    "This outcome is based on the fact that" in front of it."""
    check = cleaner()
    first = "Individuals with two copies of the A allele have fast caffeine metabolism."
    assert check.clean(first, "summary", "fallback") == first
    again = (
        "This outcome is based on the fact that individuals with two copies of "
        "the A allele have fast caffeine metabolism!"
    )
    assert check.problem(again, "result", None) == "repeat"
    assert check.problem("Fast caffeine metabolism.", "result", None) is None, "short"


def test_a_text_whose_only_sentence_is_dropped_falls_back_and_length_cuts() -> None:
    counts: dict[str, int] = {}
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    check = draft.Cleaner(plan, [SNIPPET], counts, "Alcohol Flush Reaction")
    assert (
        check.clean("Ask your doctor.", "summary", "The template.") == "The template."
    )
    assert counts == {"dropped_advice": 1, "slots_template": 1}
    long = " ".join(f"Sentence number {word} is here." for word in "abcdefghijklmnop")
    kept = check.clean(long, "headline", "fallback")
    assert len(kept) <= draft.MAX_CHARS["headline"] and kept.endswith(".")
    assert counts["dropped_length"] == 1


EYE_SUMMARY = (
    "The HERC2 gene, specifically the rs12913832 marker, influences eye color by "
    "affecting the expression of the OCA2 gene, which is involved in pigmentation."
)


def test_a_sentence_pointing_at_a_dropped_one_is_dropped_too() -> None:
    """eye_color-20261119T113106Z: the technical summary repeated the simple
    summary, then went on "This change can lead to ...". With its subject
    dropped as a repeat, "This change" pointed at nothing; now the slot falls
    back to the template, and the drop is counted apart from rule breaks."""
    counts: dict[str, int] = {}
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    check = draft.Cleaner(plan, [SNIPPET], counts, "Eye Color")
    assert check.clean(EYE_SUMMARY, "summary", "fallback") == EYE_SUMMARY
    technical = (
        f"{EYE_SUMMARY} This change can lead to reduced pigmentation in the iris, "
        "resulting in lighter eye colors like blue. It is most often seen in "
        "Europe."
    )
    assert check.clean(technical, "summary", "The template.") == "The template."
    assert counts["dropped_repeat"] == 1
    assert counts["dropped_dangling"] == 2, "every pointing sentence in a row"
    assert check.last_rule == "repeat", "the cause, for the rewrite request"


def test_the_tally_note_lists_pipeline_gaps_apart_from_the_models_drops() -> None:
    note = draft.tally_note(
        {
            "slots_model": 20,
            "slots_template": 1,
            "dropped_repeat": 3,
            "dropped_dangling": 2,
            "dropped_numbers": 1,
        }
    )
    assert "sentences dropped: numbers 1, repeat 3; pipeline gaps: dangling 2" in note
    only_gaps = draft.tally_note({"slots_model": 5, "dropped_dangling": 1})
    assert "sentences dropped: none; pipeline gaps: dangling 1" in only_gaps
    only_rules = draft.tally_note({"slots_model": 5, "dropped_advice": 1})
    assert "pipeline gaps" not in only_rules
    ordered = draft.tally_note(
        {"slots_model": 5, "dropped_dangling": 1, "sections_left_out": 1}
    )
    assert ordered.endswith("pipeline gaps: dangling 1; sections left out: 1")


def test_a_pointing_sentence_that_breaks_a_rule_counts_as_that_rule() -> None:
    """The model's own rule break is not hidden among the pipeline's drops;
    a quote or bracket before the pointing word does not hide it either."""
    counts: dict[str, int] = {}
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    check = draft.Cleaner(plan, [SNIPPET], counts, "Eye Color")
    assert check.clean(EYE_SUMMARY, "summary", "fallback") == EYE_SUMMARY
    text = (
        f"{EYE_SUMMARY} This means you should ask your doctor. "
        '"It\'s a pigment story," people say. (Their eyes differ.)'
    )
    assert check.clean(text, "summary", "The template.") == "The template."
    assert counts["dropped_repeat"] == 1 and counts["dropped_advice"] == 1
    assert counts["dropped_dangling"] == 2


def test_a_pointing_sentence_after_a_kept_one_stays() -> None:
    counts: dict[str, int] = {}
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    check = draft.Cleaner(plan, [SNIPPET], counts, "Eye Color")
    text = (
        "Ask your doctor about it. Brown eyes hold more melanin than blue eyes. "
        "This pigment absorbs light in the iris. Thesis writers love eyes."
    )
    kept = check.clean(text, "summary", "fallback")
    assert kept == (
        "Brown eyes hold more melanin than blue eyes. This pigment absorbs light "
        "in the iris. Thesis writers love eyes."
    ), "only a pointing word right after a dropped sentence counts"
    assert "dropped_dangling" not in counts


def test_one_bad_tooltip_leaves_the_results_other_texts() -> None:
    reply = recorded_reply()
    reply["outcomes"]["one_copy"]["headline_tooltip"] = "Ask your doctor about it."
    tally: dict[str, int] = {}
    entry = drafted(reply, tally=tally)
    one = entry.interpretation.outcomes["one_copy"]
    base = template().interpretation.outcomes["one_copy"]
    assert one.headline_tooltip == base.headline_tooltip, "the template's tooltip"
    assert one.outcome_summary == "You may notice warm, red cheeks soon after a drink."
    assert one.headline == "Your face probably flushes after a drink of alcohol."
    assert tally["slots_template"] == 1 and tally["dropped_advice"] == 1


def test_a_model_headline_stands_only_when_it_names_its_label() -> None:
    reply = recorded_reply()
    reply["outcomes"]["no_copies"]["headline"] = "You flush after drinking."
    reply["outcomes"]["two_copies"]["headline"] = "Alcohol turns your face red."
    entry = drafted(reply)
    outcomes = entry.interpretation.outcomes
    assert outcomes["no_copies"].headline == "Your result: No flush."
    assert outcomes["two_copies"].headline == "Your result: Flushes."
    meanings = {m.genotype: m.meaning for m in entry.markers[0].genotype_meanings}
    assert meanings["GG"] == "No copy of the A allele: No flush."
    assert draft.headline_problem("You are slowly breaking it down.", "Slow") is None
    assert draft.headline_problem("Fast, 2x faster.", "Fast") == "it has a number"
    assert draft.headline_problem("A late breakfast.", "Fast"), "not inside a word"
    bitter = ("Non-taster", "Medium taster", "Taster")
    assert draft.headline_problem("You are probably a non-taster.", "Taster", bitter)
    assert (
        draft.headline_problem("You are probably a taster.", "Taster", bitter) is None
    )
    typed = fakes.results().model_copy(
        update={
            "two_copies": fakes.results().two_copies.model_copy(
                update={"headline": "Alcohol makes your face red"}
            )
        }
    )
    seed = fakes.seed().model_copy(
        update={"effect": fakes.effect().model_copy(update={"results": typed})}
    )
    two = drafted(recorded_reply(), seed=seed).interpretation.outcomes["two_copies"]
    assert two.headline == "Alcohol makes your face red", "the curator's wins"


def test_repetition_across_slots_drops_the_later_sentence() -> None:
    reply = recorded_reply()
    repeated = reply["simple_summary"]
    reply["outcomes"]["two_copies"][
        "outcome_summary"
    ] = f"{repeated} Even a little alcohol can make your face red."
    tally: dict[str, int] = {}
    entry = drafted(reply, tally=tally)
    # The result comes first on the page, so it keeps the sentence and the
    # later summary loses it (and, left empty, takes the template's text).
    two = entry.interpretation.outcomes["two_copies"]
    assert two.outcome_summary.startswith(repeated)
    assert entry.texts.simple_summary == template().texts.simple_summary
    assert tally["dropped_repeat"] == 1


def test_the_table_tones_and_labels_come_from_the_plan_not_the_reply() -> None:
    inverted = recorded_reply()
    inverted["strategy"] = "educational"
    inverted["rules"] = [{"genotype": "GG", "outcome": "two_copies"}]
    for outcome in inverted["outcomes"].values():
        outcome["tone"], outcome["label"] = "uncertain", "Maybe"
        outcome["card_tooltip"] = "Made up."
    entry = drafted(inverted)
    table = entry.interpretation
    assert isinstance(table, DecisionTable)
    assert [table.outcome_for(g) for g in ("GG", "AG", "AA")] == [
        "no_copies",
        "one_copy",
        "two_copies",
    ]
    assert {k: (o.tone, o.label) for k, o in table.outcomes.items()} == {
        "no_copies": ("less_likely", "No flush"),
        "one_copy": ("likely", "Flushes"),
        "two_copies": ("likely", "Flushes"),
        "unavailable": ("uncertain", "Unavailable"),
    }
    assert table.outcomes["one_copy"].card_tooltip == (
        "Your rs671 genotype has one copy of the A allele. Educational, not medical "
        "advice."
    )


def test_an_educational_marker_summary_gets_no_direction() -> None:
    bare = fakes.seed().model_copy(update={"effect": None})
    reply = recorded_reply()
    reply["outcomes"] = {
        "educational": {
            "headline_tooltip": "This marker is explained, not turned into a result.",
            "outcome_summary": "The entry explains what ALDH2 does.",
        }
    }
    reply["marker_summaries"]["rs671"] = "rs671 gives faster alcohol processing."
    entry = drafted(reply, seed=bare)
    marker = entry.marker("rs671")
    assert marker is not None and "faster" not in marker.summary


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
    a reply with text is the draft; one that is not JSON falls back to the
    template after one call. The tally is kept in run.json."""
    monkeypatch.setattr(run_module.acquire_module, "acquire", fake_acquire)
    monkeypatch.setattr(run_module.refsnp_module, "resolve", fake_resolve)
    monkeypatch.setattr(
        run_module.findings_module, "structured_findings", fake_structured
    )
    folders: dict[str, Any] = {
        "runs_dir": tmp_path / "runs",
        "drafts_dir": tmp_path / "drafts",
        "cache_dir": tmp_path / "cache",
        "prompts_dir": PROMPTS,
        "fetch": lambda url: (200, b"{}"),
        "overwrite": True,
    }
    target = tmp_path / "drafts" / "pipeline" / "alcohol_flush.json"
    record = run_module.research(
        "Alcohol flushing",
        seed=fakes.seed(),
        llm=fakes.client(fakes.FakeTransport([(200, recorded_reply())])),
        now=lambda: datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc),
        **folders,
    )
    assert record.error is None and record.drafter == "llm"
    assert record.llm is not None and record.llm.calls == 1
    assert record.tally.get("slots_model", 0) > 10, record.tally
    assert not [check for check in record.checks if check.level == "error"]
    entry = TraitEntry.model_validate(json.loads(target.read_text("utf-8")))
    assert entry.provenance.prompt_version == record.llm.prompt_version
    one = entry.interpretation.outcomes["one_copy"]
    assert one.finding_ids and entry.evidence.findings[-1].id in one.finding_ids

    record = run_module.research(
        "Alcohol flushing",
        seed=fakes.seed(),
        llm=fakes.client(fakes.FakeTransport([(200, "not json")])),
        now=lambda: datetime(2026, 11, 15, 13, 0, tzinfo=timezone.utc),
        **folders,
    )
    assert record.error is None and record.drafter == "template"
    failed = next(step for step in record.steps if step.name == "draft_llm")
    assert failed.status == "failed" and "LLMError" in (failed.detail or "")
    entry = TraitEntry.model_validate(json.loads(target.read_text("utf-8")))
    assert entry.provenance.prompt_version is None, "no prompt wrote this draft"
    assert entry.interpretation.outcomes["one_copy"].headline == "Your result: Flushes."


def test_two_results_may_say_the_same_but_the_page_repeats_neither() -> None:
    """A reader sees only their own result: two genotypes with the same
    result may share a sentence; a section that repeats it loses it."""
    reply = recorded_reply()
    shared = "Acetaldehyde builds up in your blood after a drink."
    warm = "People often feel warm in the face and neck after a small glass."
    reply["outcomes"]["one_copy"]["outcome_summary"] = shared
    reply["outcomes"]["two_copies"]["outcome_summary"] = shared
    reply["practical_takeaway"][0]["body"] = f"{shared} {warm}"
    entry = drafted(reply)
    outcomes = entry.interpretation.outcomes
    assert outcomes["one_copy"].outcome_summary == shared
    assert outcomes["two_copies"].outcome_summary == shared
    assert entry.texts.practical_takeaway[0].body == warm


def test_a_one_word_headline_is_not_a_sentence() -> None:
    reply = recorded_reply()
    reply["outcomes"]["one_copy"]["headline"] = "flushes"
    entry = drafted(reply)
    assert entry.interpretation.outcomes["one_copy"].headline == "Your result: Flushes."
    assert (
        draft.headline_problem("Darker eyes", "Darker eyes") == "it is not a sentence"
    )


def test_review_fixes_for_the_sentence_checks() -> None:
    # A section may use the year of its snippet's paper ("Crabb et al. 1989").
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    check = draft.Cleaner(
        plan, [SNIPPET], {}, "Alcohol Flush Reaction", fakes.sources()
    )
    assert check.problem("A 1989 study of liver samples.", "section", None) is None
    # Star alleles and enzyme subfamilies are names, not numbers.
    for name in ("CYP1A2*1F", "ALDH2*2", "cytochrome P450 1A2"):
        assert check.problem(f"The {name} enzyme matters.", "summary", None) is None
    # Repeats are whole words: "a allele" is not inside "aa allele".
    check.clean(
        "People with the aa allele have fast caffeine metabolism.", "summary", "x"
    )
    assert check.problem(
        "The a allele have fast caffeine metabolism.", "summary", None
    ) != ("repeat")
    # A result's own label ("Medium") is never an in-between word.
    medium = fakes.effect().model_copy(
        update={"results": fakes.results("Low", "Medium", "Medium")}
    )
    dominant = cleaner(fakes.seed().model_copy(update={"effect": medium}))
    assert dominant.problem("Your result is medium.", "result", "Medium") is None
    assert dominant.problem("It sits in between.", "result", "Low") == "direction"
    assert dominant.problem_in_title("Ask a doctor first")
    assert dominant.problem_in_title("Flushing in 20 minutes")
    assert not dominant.problem_in_title("The enzyme behind it")


def test_a_headline_is_checked_after_its_sentences_are() -> None:
    """The label must survive the sentence checks: here it was only in a
    sentence dropped for advice."""
    reply = recorded_reply()
    reply["outcomes"]["two_copies"][
        "headline"
    ] = "Alcohol turns your face red. Your face flushes, so you should avoid drinks."
    reply["simple"][0]["title"] = "Should you avoid alcohol? See a doctor"
    entry = drafted(reply)
    assert (
        entry.interpretation.outcomes["two_copies"].headline == "Your result: Flushes."
    )
    assert entry.texts.layers.simple[0].title == draft.UNTITLED  # advice in it


def test_an_educational_entry_is_asked_for_no_headline() -> None:
    base = draft.compact_schema((PROMPTS / draft.SCHEMA).read_text("utf-8"))
    bare = fakes.seed().model_copy(update={"effect": None})
    plan = plan_entry(bare, fakes.resolved(), ALLELES, fakes.findings())
    item = draft.prose_schema(base, plan, fakes.resolved())["properties"]["outcomes"]
    assert "headline" not in item["properties"]["educational"]["properties"]


def test_failed_headlines_are_asked_once_more_in_a_short_call() -> None:
    """qwen2.5:7b often wrote the bare label ("Darker eyes") as the headline;
    one short second call asks again for those only."""
    reply = recorded_reply()
    reply["outcomes"]["no_copies"]["headline"] = "No flush"
    reply["outcomes"]["two_copies"]["headline"] = "Flushes"
    again = {
        "no_copies": "You probably have no flush reaction to alcohol.",
        "two_copies": "Your face probably flushes after 2 drinks.",  # a number
    }
    transport = fakes.FakeTransport([(200, reply), (200, again)])
    tally: dict[str, int] = {}
    entry = drafted(transport, tally=tally)
    outcomes = entry.interpretation.outcomes
    assert outcomes["no_copies"].headline == again["no_copies"]
    assert outcomes["two_copies"].headline == "Your result: Flushes.", "it has a number"
    assert tally["reask_calls"] == 1 and tally["reask_kept"] == 1
    assert tally["slots_template"] == 1
    asked = transport.requests[1]["messages"][1]["content"]
    assert '- no_copies: "No flush"' in asked and "one_copy" not in asked
    assert len(asked) < 600, "a short call, not the whole prompt again"
    meanings = {m.genotype: m.meaning for m in entry.markers[0].genotype_meanings}
    assert meanings["GG"].endswith(again["no_copies"])


def test_a_headline_may_name_its_label_by_the_stem() -> None:
    labels = ["No flush", "Flushes", "Flushes"]
    assert (
        draft.headline_problem("Your face is probably flushing.", "Flushes", labels)
        is None
    )
    assert (
        draft.headline_problem("You can probably digest lactose.", "Digests lactose")
        is None
    )
    assert draft.headline_problem("You process caffeine quickly.", "Fast"), "a synonym"
    bitter = ["Non-taster", "Medium taster", "Taster"]
    assert draft.headline_problem("You are probably a non-taster.", "Taster", bitter)


def test_a_negation_or_a_split_label_does_not_name_it() -> None:
    """Stage 6 review probes: a negation reverses a label, and a label's
    words must stand together."""
    flush = ["No flush", "Flushes", "Flushes"]
    assert draft.headline_problem(
        "You probably do not flush after drinking.", "Flushes", flush
    )
    assert draft.headline_problem("You may not digest lactose well.", "Digests lactose")
    assert (
        draft.headline_problem("You probably have no flush at all.", "No flush", flush)
        is None
    )
    bitter = ["Non-taster", "Medium taster", "Taster"]
    assert draft.headline_problem("Nonetheless you are a taster.", "Non-taster", bitter)
    assert draft.headline_problem(
        "You are a taster, not a medium one.", "Medium taster", bitter
    )
    assert (
        draft.headline_problem("You are probably a non-taster.", "Non-taster", bitter)
        is None
    )


def test_a_model_headline_equal_to_the_built_one_is_not_asked_again() -> None:
    """Review bug: "Your result: Flushes." from the model counted as a model
    slot, and a re-ask then subtracted a template slot that never was."""
    reply = recorded_reply()
    reply["outcomes"]["two_copies"]["headline"] = "Your result: Flushes."
    transport = fakes.FakeTransport([(200, reply)])
    tally: dict[str, int] = {}
    entry = drafted(transport, tally=tally)
    assert (
        entry.interpretation.outcomes["two_copies"].headline == "Your result: Flushes."
    )
    assert "reask_calls" not in tally and "slots_template" not in tally
    assert len(transport.requests) == 1


def test_a_failed_re_ask_keeps_the_built_headline_and_the_draft() -> None:
    reply = recorded_reply()
    reply["outcomes"]["one_copy"]["headline"] = "Flushes"
    transport = fakes.FakeTransport([(200, reply), (500, "down"), (500, "down")])
    tally: dict[str, int] = {}
    notes: list[str] = []
    entry = drafted(transport, tally=tally, notes=notes)
    assert entry.interpretation.outcomes["one_copy"].headline == "Your result: Flushes."
    assert tally["reask_failed"] == 1 and tally["slots_template"] == 1
    assert any(n.startswith("the headline re-ask failed: HTTP 500") for n in notes)


# -- the curated size and the rewrite ----------------------------------------


def test_the_schema_asks_for_the_curated_number_of_sections() -> None:
    base = draft.compact_schema((PROMPTS / draft.SCHEMA).read_text("utf-8"))
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    schema = draft.prose_schema(base, plan, fakes.resolved())
    simple = schema["properties"]["simple"]
    assert (simple["minItems"], simple["maxItems"]) == (3, 4)
    assert schema["properties"]["research_spotlight"]["minItems"] == 4
    body = schema["$defs"]["SectionProse"]["properties"]["body"]
    assert body["minLength"] == draft.MIN_SECTION_CHARS and "maxLength" not in body
    bare = draft.prose_schema(base, plan, fakes.resolved(), has_snippets=False)
    assert bare["properties"]["research_spotlight"]["minItems"] == 1, "no studies"
    fewest = sum(fewest for fewest, _ in draft.SECTION_COUNTS.values())
    assert fewest == 17, "the hand-written alcohol entry has 17 sections"


def test_the_same_point_in_other_words_is_a_repeat() -> None:
    plan = plan_entry(fakes.seed(), fakes.resolved(), ALLELES, fakes.findings())
    cleaner = draft.Cleaner(plan, [], {}, "Alcohol Flush Reaction")
    cleaner.kept("The A allele makes the ALDH2 enzyme much less active.", "section")
    other_order = "With the A allele, the ALDH2 enzyme is much less active."
    assert cleaner.problem(other_order, "section", None) == "repeat"
    new_point = "Acetaldehyde then widens the small blood vessels of the face."
    assert cleaner.problem(new_point, "section", None) is None


def test_a_left_out_section_is_written_again_in_one_call() -> None:
    reply = recorded_reply()
    # A copy of the first simple section: left out as a repeat.
    reply["practical_takeaway"][0] = dict(reply["simple"][0], title="Again")
    new = {
        "title": "At a party",
        "body": "Someone who flushes may be asked if they feel unwell after one glass.",
    }
    transport = fakes.FakeTransport(
        [(200, reply), (200, {"practical_takeaway": [new]})]
    )
    tally: dict[str, int] = {}
    entry = drafted(transport, tally=tally)
    practical = entry.texts.practical_takeaway
    assert [s.title for s in practical] == [
        "Without the variant",
        "What the result does not say",
        "At a party",
    ]
    assert tally["sections_left_out"] == 1
    assert tally["rewrite_calls"] == 1 and tally["rewrite_kept"] == 1
    first, again = transport.requests
    asked = again["messages"][1]["content"]
    assert asked.startswith(first["messages"][1]["content"]), "the same prompt first"
    assert '- Left out from practical_takeaway: "Again", because it repeated' in asked
    assert "- Write exactly: 1 for practical_takeaway." in asked


def test_a_failed_rewrite_keeps_the_draft_and_an_empty_layer_gets_the_template() -> (
    None
):
    reply = recorded_reply()
    reply["research_spotlight"] = []  # a server that ignored the counts
    transport = fakes.FakeTransport([(200, reply), (500, "down"), (500, "down")])
    tally: dict[str, int] = {}
    notes: list[str] = []
    entry = drafted(transport, tally=tally, notes=notes)
    template_spotlight = template().texts.research_spotlight
    assert entry.texts.research_spotlight == template_spotlight
    assert tally["rewrite_failed"] == 4 and tally["slots_template"] == 1
    assert any(
        n.startswith("the rewrite call failed: HTTP 500") for n in notes
    ), "why, for run.json"


def test_the_template_says_the_result_in_plain_words() -> None:
    simple = template().texts.layers.simple[0]
    assert simple.title == "What your result says"
    assert simple.body == (
        "Alcohol Flush Reaction is linked to one marker, rs671, in the ALDH2 gene. "
        "Everyone has two copies of this marker, one from each parent, and each "
        "copy carries the letter G or A. With one or two copies of A the result "
        'is "Flushes"; with none it is "No flush".'
    )
    genetic = template().texts.layers.genetic[0].body
    assert genetic.startswith(
        "This trait counts how many of your two copies carry the letter A; one "
        "copy is enough to give the same result as two."
    )


def test_the_prompt_says_how_many_sections_each_layer_needs() -> None:
    transport = fakes.FakeTransport([(200, recorded_reply())])
    drafted(transport)
    user: str = transport.requests[0]["messages"][1]["content"]
    assert "- simple: 3 or 4 sections" in user
    assert "- research_spotlight: 4 or 5 sections" in user


def test_a_section_cut_too_short_is_left_out_and_counted_once() -> None:
    reply = recorded_reply()
    # Advice drops the second sentence; the short rest is not enough.
    reply["technical"][2]["body"] = "Other genes matter. You should avoid alcohol."
    bad_again = {"title": "Again", "body": "You should drink less, see a doctor."}
    transport = fakes.FakeTransport([(200, reply), (200, {"technical": [bad_again]})])
    tally: dict[str, int] = {}
    entry = drafted(transport, tally=tally)
    assert len(entry.texts.layers.technical) == 2
    assert tally["sections_left_out"] == 1, "the failed rewrite is not counted again"
    assert tally["rewrite_failed"] == 1 and tally["rewrite_kept"] == 0
    asked = transport.requests[1]["messages"][1]["content"]
    assert "because too little of it was left after the checks" in asked


def test_a_title_used_twice_in_a_layer_is_numbered() -> None:
    reply = recorded_reply()
    for section in reply["simple"]:
        section["title"] = "Same"
    entry = drafted(reply)
    titles = [section.title for section in entry.texts.layers.simple]
    assert titles == ["Same", "Same (2)", "Same (3)"]
