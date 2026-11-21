"""The trait-entry schema: round trip, rejection of inconsistent entries, approval."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.models.trait import (
    TraitEntry,
    all_genotypes,
    approve,
    content_sha256,
    entry_json,
    evidence_note,
    is_approved,
    normalize_genotype,
)

ROOT = Path(__file__).resolve().parents[3]
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"


def load_manual() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(MANUAL.read_text(encoding="utf-8"))
    return data


def test_normalize_genotype_orders_and_rejects() -> None:
    assert normalize_genotype("ga") == "AG"
    assert normalize_genotype("AG") == "AG"
    for bad in ("A", "AAA", "A-", "ID", "GA?"):
        with pytest.raises(ValueError):
            normalize_genotype(bad)
    assert all_genotypes(["G", "A"]) == {"AA", "AG", "GG"}


def test_manual_entry_round_trips_and_is_approved() -> None:
    data = load_manual()
    entry = TraitEntry.model_validate(data)
    assert entry_json(entry) == data, "an empty citations block is not written"
    assert entry.citations == {}
    assert is_approved(entry)
    assert entry.primary_marker is not None and entry.primary_marker.rsid == "rs671"
    assert evidence_note(entry) == "Reported in two included studies."


def test_editing_an_approved_entry_demotes_it() -> None:
    entry = TraitEntry.model_validate(load_manual())
    edited = entry.model_copy(
        update={"texts": entry.texts.model_copy(update={"description": "Edited."})}
    )
    assert not is_approved(edited)
    assert content_sha256(edited) != content_sha256(entry)
    reapproved = approve(edited, "tester", datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert is_approved(reapproved)
    assert reapproved.review.reviewer == "tester"


def test_hash_ignores_the_review_block_only() -> None:
    entry = TraitEntry.model_validate(load_manual())
    draft = entry.model_copy(
        update={
            "review": entry.review.model_copy(
                update={
                    "status": "draft",
                    "reviewer": None,
                    "approved_at": None,
                    "approved_sha256": None,
                }
            )
        }
    )
    assert content_sha256(draft) == content_sha256(entry)
    assert not is_approved(draft)


@pytest.mark.parametrize(
    "mutate,message",
    [
        (
            lambda d: d["interpretation"]["rules"].pop(),
            "rules must cover every genotype",
        ),
        (
            lambda d: (
                d["interpretation"]["rules"].__setitem__(
                    0, {"genotype": "GA", "outcome": "no_copies"}
                )
                or d["interpretation"]["rules"].append(
                    {"genotype": "GG", "outcome": "one_copy"}
                )
            ),
            "overlap",
        ),
        (lambda d: d["interpretation"]["outcomes"].pop("unavailable"), "unavailable"),
        (
            lambda d: d["interpretation"]["rules"].__setitem__(
                0, {"genotype": "GG", "outcome": "missing_key"}
            ),
            "unknown outcome",
        ),
        (
            lambda d: d["interpretation"].__setitem__("primary_marker", "rs999"),
            "primary marker",
        ),
        (
            lambda d: d["markers"][0]["genotype_meanings"].pop(),
            "genotype meanings must cover",
        ),
        (
            lambda d: d["markers"][0]["genotype_meanings"][0].__setitem__(
                "outcome", "one_copy"
            ),
            "disagrees with its rule",
        ),
        (lambda d: d["markers"][0]["finding_ids"].append("f99"), "unknown findings"),
        (
            lambda d: d["texts"]["layers"]["simple"][0]["finding_ids"].append("f99"),
            "unknown findings",
        ),
        (
            lambda d: d["evidence"]["findings"][0].__setitem__("source_id", "nope"),
            "unknown source",
        ),
        (lambda d: d["markers"][0].__setitem__("alleles", ["A", "A"]), "distinct"),
        (
            lambda d: d["markers"][0]["placements"].append(
                dict(d["markers"][0]["placements"][0])
            ),
            "one placement per genome build",
        ),
        (
            lambda d: d["interpretation"]["outcomes"]["unavailable"].__setitem__(
                "tone", "likely"
            ),
            "must be uncertain",
        ),
        (lambda d: d["review"].__setitem__("reviewer", None), "approval needs"),
        (lambda d: d.__setitem__("extra", 1), "extra"),
    ],
)
def test_inconsistent_entries_are_rejected(mutate: Any, message: str) -> None:
    data = load_manual()
    mutate(data)
    with pytest.raises(ValidationError, match=message):
        TraitEntry.model_validate(data)


def test_educational_entries_have_one_uncertain_outcome() -> None:
    data = load_manual()
    data["interpretation"] = {
        "strategy": "educational",
        "outcomes": {
            "educational": {
                "tone": "uncertain",
                "label": "Educational",
                "headline": "No personal result is derived for this trait.",
                "headline_tooltip": "Shown for learning only.",
                "card_tooltip": "Shown for learning only.",
                "outcome_summary": "The research does not support a genotype table.",
            }
        },
    }
    for meaning in data["markers"][0]["genotype_meanings"]:
        meaning.pop("outcome")
    data["review"] = {"status": "draft"}
    entry = TraitEntry.model_validate(data)
    assert (
        entry.primary_marker is None and entry.interpretation.strategy == "educational"
    )
    data["interpretation"]["outcomes"]["extra"] = data["interpretation"]["outcomes"][
        "educational"
    ]
    with pytest.raises(ValidationError, match="exactly one"):
        TraitEntry.model_validate(data)


def test_evidence_note_counts_studies_not_findings() -> None:
    data = load_manual()
    data["evidence"]["findings"][3]["support"] = "contradicts"
    data["review"] = {"status": "draft"}
    entry = TraitEntry.model_validate(data)
    # Both the supporting and the contradicting finding come from Cho 2023.
    assert evidence_note(entry) == (
        "Reported in two included studies. One included study disagrees."
    )
    for finding in data["evidence"]["findings"]:
        finding["support"] = "context"
    entry = TraitEntry.model_validate(data)
    assert evidence_note(entry).startswith("No included study")
