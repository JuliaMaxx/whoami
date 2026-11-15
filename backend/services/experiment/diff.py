"""Count what a curator changed between a first-pass draft and the approved entry.

Slots are compared by path, prose and facts separately, so the thesis can say
how much of a first pass survived review and which facts (findings, alleles,
rules) had to be corrected. The changed paths are kept with both texts so a
human can audit every count."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.models.trait import DecisionTable, TraitEntry
from backend.services.catalog import read_entry

from .slots import facts, slots

PREVIEW = 200
Kind = Literal["text", "fact"]
Change = Literal["changed", "added", "removed"]


class ExperimentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SlotCounts(ExperimentModel):
    changed: int = 0
    added: int = 0
    removed: int = 0
    unchanged: int = 0


class SlotChange(ExperimentModel):
    """One slot that differs, with both texts cut to ``PREVIEW`` characters."""

    kind: Kind
    change: Change
    path: str
    before: str | None = None  # None: the slot is new in the approved entry
    after: str | None = None  # None: the approved entry dropped the slot


class DiffResult(ExperimentModel):
    trait_id: str
    texts: SlotCounts
    facts: SlotCounts
    findings_rejected: list[str]  # in the first pass, absent from the approved entry
    findings_added: list[str]
    alleles_changed: list[str]  # markers whose studied allele pair differs
    outcomes_changed: list[str]  # genotypes whose rule maps to another outcome key
    changes: list[SlotChange]


def diff_entries(first_pass: TraitEntry, approved: TraitEntry) -> DiffResult:
    text_counts, text_changes = _compare("text", slots(first_pass), slots(approved))
    fact_counts, fact_changes = _compare("fact", facts(first_pass), facts(approved))
    before_ids = [finding.id for finding in first_pass.evidence.findings]
    after_ids = [finding.id for finding in approved.evidence.findings]
    before_rules, after_rules = _rules(first_pass), _rules(approved)
    return DiffResult(
        trait_id=approved.id,
        texts=text_counts,
        facts=fact_counts,
        findings_rejected=[item for item in before_ids if item not in after_ids],
        findings_added=[item for item in after_ids if item not in before_ids],
        alleles_changed=[
            marker.rsid
            for marker in first_pass.markers
            if (other := approved.marker(marker.rsid)) is not None
            and sorted(other.alleles) != sorted(marker.alleles)
        ],
        outcomes_changed=[
            genotype
            for genotype, outcome in before_rules.items()
            if genotype in after_rules and after_rules[genotype] != outcome
        ],
        changes=[*text_changes, *fact_changes],
    )


def diff_files(draft_path: Path | str, approved_path: Path | str) -> DiffResult:
    """Read two entry files and diff them; the review block is never compared."""
    return diff_entries(read_entry(Path(draft_path)), read_entry(Path(approved_path)))


def _compare(
    kind: Kind, before: dict[str, str], after: dict[str, str]
) -> tuple[SlotCounts, list[SlotChange]]:
    counts = SlotCounts()
    changes: list[SlotChange] = []
    for path in [*before, *(path for path in after if path not in before)]:
        old, new = before.get(path), after.get(path)
        if old == new:
            counts.unchanged += 1
            continue
        change: Change
        if old is None:
            change = "added"
            counts.added += 1
        elif new is None:
            change = "removed"
            counts.removed += 1
        else:
            change = "changed"
            counts.changed += 1
        changes.append(
            SlotChange(
                kind=kind,
                change=change,
                path=path,
                before=_preview(old),
                after=_preview(new),
            )
        )
    return counts, changes


def _preview(text: str | None) -> str | None:
    if text is None or len(text) <= PREVIEW:
        return text
    return text[: PREVIEW - 3] + "..."


def _rules(entry: TraitEntry) -> dict[str, str]:
    if isinstance(entry.interpretation, DecisionTable):
        return {rule.genotype: rule.outcome for rule in entry.interpretation.rules}
    return {}
