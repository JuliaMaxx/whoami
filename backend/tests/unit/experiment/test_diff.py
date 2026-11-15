"""Counting what a curator changed: nothing for an entry against itself, and
exactly the edits made otherwise. All edits are fictional."""

import json
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import TraitEntry
from backend.services.experiment.diff import (
    AlleleCheck,
    Citations,
    SlotCounts,
    diff_entries,
    diff_files,
)
from backend.services.experiment.slots import facts, slots

ROOT = Path(__file__).resolve().parents[4]
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"


def load() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(MANUAL.read_text(encoding="utf-8"))
    return data


def context_marker(alleles: list[str]) -> dict[str, Any]:
    first, second = sorted(alleles)
    return {
        "rsid": "rs1229984",
        "gene": "ADH1B",
        "summary": "Fictional context marker for this test.",
        "alleles": alleles,
        "placements": [
            {"genome_build": "GRCh37", "chromosome": "4", "position": 100239319}
        ],
        "genotype_meanings": [
            {
                "genotype": first * 2,
                "meaning": "Two reference copies.",
                "effect": "Typical",
                "outcome": "no_copies",
            },
            {
                "genotype": first + second,
                "meaning": "One copy of each.",
                "effect": "Faster",
                "outcome": "one_copy",
            },
            {
                "genotype": second * 2,
                "meaning": "Two variant copies.",
                "effect": "Faster",
            },
        ],
        "finding_ids": ["f1"],
    }


@pytest.fixture
def approved() -> TraitEntry:
    data = load()
    data["markers"].append(context_marker(["C", "T"]))
    return TraitEntry.model_validate(data)


@pytest.fixture
def first_pass() -> TraitEntry:
    """The approved entry before review: a wrong allele pair on the context
    marker, a finding the curator rejected, and one outcome headline rewritten."""
    data = load()
    data["markers"].append(context_marker(["C", "G"]))
    data["evidence"]["findings"].append(
        {
            "id": "f5",
            "source_id": "cho_2023",
            "statement": "Fictional: flushing was reported by every participant.",
            "locator": "Discussion, paragraph 9",
            "support": "supports",
            "rsid": "rs671",
            "allele": "A",
        }
    )
    outcome = data["interpretation"]["outcomes"]["one_copy"]
    outcome["headline"] = "You will flush after drinking alcohol."
    return TraitEntry.model_validate(data)


def test_an_entry_against_itself_is_all_unchanged(approved: TraitEntry) -> None:
    result = diff_entries(approved, approved)
    assert result.trait_id == "alcohol_flush"
    assert result.texts == SlotCounts(unchanged=len(slots(approved)))
    assert result.facts == SlotCounts(unchanged=len(facts(approved)))
    assert result.changes == []
    assert result.findings_rejected == [] and result.findings_added == []
    assert result.alleles_changed == [] and result.outcomes_changed == []


def test_edits_are_counted_exactly_once_each(
    first_pass: TraitEntry, approved: TraitEntry
) -> None:
    result = diff_entries(first_pass, approved)
    texts = {(c.change, c.path) for c in result.changes if c.kind == "text"}
    assert texts == {
        ("changed", "outcomes[one_copy].headline"),
        ("removed", "markers[rs1229984].meanings[CG].meaning"),
        ("removed", "markers[rs1229984].meanings[CG].effect"),
        ("removed", "markers[rs1229984].meanings[GG].meaning"),
        ("removed", "markers[rs1229984].meanings[GG].effect"),
        ("added", "markers[rs1229984].meanings[CT].meaning"),
        ("added", "markers[rs1229984].meanings[CT].effect"),
        ("added", "markers[rs1229984].meanings[TT].meaning"),
        ("added", "markers[rs1229984].meanings[TT].effect"),
        ("removed", "findings[f5].statement"),
        ("removed", "findings[f5].locator"),
    }
    assert result.texts == SlotCounts(
        changed=1, added=4, removed=6, unchanged=len(slots(approved)) - 5
    )
    checked = {(c.change, c.path) for c in result.changes if c.kind == "fact"}
    assert checked == {
        ("changed", "markers[rs1229984].alleles"),
        ("removed", "markers[rs1229984].meanings[CG].outcome"),
        ("added", "markers[rs1229984].meanings[CT].outcome"),
        ("removed", "findings[f5].source_id"),
        ("removed", "findings[f5].support"),
        ("removed", "findings[f5].rsid"),
        ("removed", "findings[f5].allele"),
    }
    assert result.facts == SlotCounts(
        changed=1, added=1, removed=5, unchanged=len(facts(approved)) - 2
    )
    assert result.findings_rejected == ["f5"] and result.findings_added == []
    assert result.alleles_changed == ["rs1229984"]
    assert result.alleles == [
        AlleleCheck(
            rsid="rs671",
            studied_before="A/G",
            studied_after="A/G",
            effect_before="A",
            effect_after="A",
            verdict="unchanged",
        ),
        AlleleCheck(
            rsid="rs1229984",
            studied_before="C/G",
            studied_after="C/T",
            effect_before="",
            effect_after="",
            verdict="changed",
        ),
    ]
    assert result.citations == Citations(
        findings=5,
        accurate=4,
        corrected=[],
        paragraphs_first_pass=17,
        cited_first_pass=17,
        paragraphs_approved=17,
        cited_approved=17,
    )
    assert result.citations.accuracy == 0.8
    assert result.outcomes_changed == []
    headline = next(
        c for c in result.changes if c.path == "outcomes[one_copy].headline"
    )
    assert headline.before == "You will flush after drinking alcohol."
    assert headline.after == "You are likely to flush after drinking alcohol."
    alleles = next(c for c in result.changes if c.path == "markers[rs1229984].alleles")
    assert (alleles.before, alleles.after) == ("C/G", "C/T")


def test_a_rule_pointing_elsewhere_is_an_outcome_change(approved: TraitEntry) -> None:
    data = approved.model_dump(mode="json")
    for rule in data["interpretation"]["rules"]:
        if rule["genotype"] == "AA":
            rule["outcome"] = "one_copy"
    for meaning in data["markers"][0]["genotype_meanings"]:
        if meaning["genotype"] == "AA":
            meaning["outcome"] = "one_copy"
    result = diff_entries(TraitEntry.model_validate(data), approved)
    assert result.outcomes_changed == ["AA"]
    assert {c.path for c in result.changes} == {
        "rules[AA]",
        "markers[rs671].meanings[AA].outcome",
    }
    assert result.texts.changed == 0 and result.facts.changed == 2
    # A finding the curator added during review.
    data = approved.model_dump(mode="json")
    data["evidence"]["findings"].append(
        {
            "id": "f6",
            "source_id": "crabb_1989",
            "statement": "Fictional: added by the curator.",
            "locator": "Table 2",
            "support": "context",
        }
    )
    result = diff_entries(approved, TraitEntry.model_validate(data))
    assert result.findings_added == ["f6"] and result.findings_rejected == []
    assert result.texts.added == 2 and result.facts.added == 2


def test_diff_files_reads_both_entries_and_truncates_long_texts(
    tmp_path: Path, approved: TraitEntry
) -> None:
    data = approved.model_dump(mode="json")
    data["texts"]["description"] = "x" * 300
    draft_path, approved_path = tmp_path / "draft.json", tmp_path / "approved.json"
    draft_path.write_text(json.dumps(data), encoding="utf-8")
    approved_path.write_text(
        json.dumps(approved.model_dump(mode="json")), encoding="utf-8"
    )
    result = diff_files(draft_path, approved_path)
    assert result.texts.changed == 1 and result.facts.changed == 0
    [change] = result.changes
    assert change.path == "texts.description" and change.change == "changed"
    assert change.before is not None
    assert len(change.before) == 200 and change.before.endswith("...")
    assert change.after == approved.texts.description


def test_an_inserted_paragraph_counts_once(approved: TraitEntry) -> None:
    """A paragraph added at the top of a block is two added texts and one added
    citation list; the paragraphs below it are not counted as changed."""
    data = approved.model_dump(mode="json")
    data["texts"]["layers"]["genetic"].insert(
        0, {"title": "Fictional opener", "body": "Added in review.", "finding_ids": []}
    )
    result = diff_entries(approved, TraitEntry.model_validate(data))
    assert result.texts == SlotCounts(added=2, unchanged=len(slots(approved)))
    assert result.facts == SlotCounts(added=1, unchanged=len(facts(approved)))
    assert result.citations.paragraphs_approved == 18
    assert result.citations.cited_approved == 17


def test_a_retitled_paragraph_is_one_changed_title(approved: TraitEntry) -> None:
    data = approved.model_dump(mode="json")
    data["texts"]["layers"]["simple"][1]["title"] = "Fictional retitle"
    retitled = TraitEntry.model_validate(data)
    result = diff_entries(approved, retitled)
    assert [(c.change, c.path) for c in result.changes] == [
        ("changed", "texts.layers.simple[Fictional retitle].title")
    ]
    assert result.facts == SlotCounts(unchanged=len(facts(approved)))
    # A retitle and an insertion in one block: the extra paragraph is added.
    data["texts"]["layers"]["simple"].append({"title": "New", "body": "Fictional."})
    result = diff_entries(approved, TraitEntry.model_validate(data))
    assert (result.texts.changed, result.texts.added, result.texts.removed) == (
        1,
        2,
        0,
    )


def test_citation_accuracy_counts_kept_findings_with_the_same_locator(
    approved: TraitEntry,
) -> None:
    """The first pass cited f1 at another place, quoted f2 differently, cited
    nothing in one paragraph, and had f5, which the curator rejected."""
    data = approved.model_dump(mode="json")
    findings = {finding["id"]: finding for finding in data["evidence"]["findings"]}
    findings["f1"]["locator"] = "Fictional: Table 9"
    findings["f2"]["quote"] = "Fictional quote."
    data["texts"]["practical_takeaway"][0]["finding_ids"] = []
    data["evidence"]["findings"].append(
        {
            "id": "f5",
            "source_id": "cho_2023",
            "statement": "Fictional: rejected in review.",
            "locator": "Discussion",
            "support": "context",
        }
    )
    result = diff_entries(TraitEntry.model_validate(data), approved)
    assert result.citations == Citations(
        findings=5,
        accurate=2,
        corrected=["f1", "f2"],
        paragraphs_first_pass=17,
        cited_first_pass=16,
        paragraphs_approved=17,
        cited_approved=17,
    )
    assert result.citations.accuracy == 0.4
    assert result.findings_rejected == ["f5"]


def test_a_reverse_strand_first_pass_is_named_as_such(approved: TraitEntry) -> None:
    complement = {"A": "T", "C": "G", "G": "C", "T": "A"}
    data = approved.model_dump(mode="json")
    marker = data["markers"][0]
    marker["alleles"] = [complement[allele] for allele in marker["alleles"]]
    for meaning in marker["genotype_meanings"]:
        meaning["genotype"] = "".join(complement[c] for c in meaning["genotype"])
    for rule in data["interpretation"]["rules"]:
        rule["genotype"] = "".join(complement[c] for c in rule["genotype"])
    for finding in data["evidence"]["findings"]:
        finding["allele"] = complement[finding["allele"]]
    result = diff_entries(TraitEntry.model_validate(data), approved)
    [check, context] = result.alleles
    assert (check.rsid, check.verdict) == ("rs671", "reverse strand")
    assert (check.studied_before, check.studied_after) == ("C/T", "A/G")
    assert (check.effect_before, check.effect_after) == ("T", "A")
    assert context.verdict == "unchanged"
    # Only the counted allele moved: the pair is right, the effect allele is not.
    data = approved.model_dump(mode="json")
    for finding in data["evidence"]["findings"]:
        finding["allele"] = "G"
    [check, _] = diff_entries(TraitEntry.model_validate(data), approved).alleles
    assert (check.verdict, check.effect_before, check.effect_after) == (
        "changed",
        "G",
        "A",
    )
    # A marker only one version has.
    data = approved.model_dump(mode="json")
    data["markers"].pop()
    checks = diff_entries(TraitEntry.model_validate(data), approved).alleles
    assert [(c.rsid, c.verdict) for c in checks] == [
        ("rs671", "unchanged"),
        ("rs1229984", "added"),
    ]
