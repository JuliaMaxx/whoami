"""Count what a curator changed between a first-pass draft and the approved entry.

Slots are compared by path, prose and facts separately, so the thesis can say
how much of a first pass survived review and which facts (findings, alleles,
rules) had to be corrected. The changed paths are kept with both texts so a
human can audit every count.

Paragraphs are matched by title within their block. A paragraph whose title is
gone from the approved entry is paired, in order, with a paragraph of the same
block whose title is new, so a retitle counts as one changed title rather than
a removed and an added paragraph."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.models.trait import DecisionTable, Marker, TraitEntry
from backend.services.catalog import read_entry

from .slots import SectionKeys, facts, section_keys, slots

PREVIEW = 200
Kind = Literal["text", "fact"]
Change = Literal["changed", "added", "removed"]
AlleleVerdict = Literal["unchanged", "reverse strand", "changed", "added", "removed"]
COMPLEMENT = {"A": "T", "C": "G", "G": "C", "T": "A"}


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


class Citations(ExperimentModel):
    """Citation accuracy: how many first-pass findings survived review with the
    same source, locator and quote, and how many paragraphs cite a finding."""

    findings: int  # findings in the first pass
    accurate: int  # kept with source_id, locator and quote unchanged
    corrected: list[str]  # kept, but the source, locator or quote was changed
    paragraphs_first_pass: int
    cited_first_pass: int  # paragraphs citing at least one finding
    paragraphs_approved: int
    cited_approved: int

    @property
    def accuracy(self) -> float | None:
        return self.accurate / self.findings if self.findings else None


class AlleleCheck(ExperimentModel):
    """One marker's studied allele pair and the allele its findings report (the
    counted, effect allele), first pass against approved entry."""

    rsid: str
    studied_before: str | None  # None: the marker is not in that version
    studied_after: str | None
    effect_before: str  # "" when no finding on the marker names an allele
    effect_after: str
    verdict: AlleleVerdict


class DiffResult(ExperimentModel):
    trait_id: str
    texts: SlotCounts
    facts: SlotCounts
    findings_rejected: list[str]  # in the first pass, absent from the approved entry
    findings_added: list[str]
    citations: Citations
    alleles: list[AlleleCheck]  # every marker of either version
    alleles_changed: list[str]  # markers whose studied allele pair differs
    outcomes_changed: list[str]  # genotypes whose rule maps to another outcome key
    changes: list[SlotChange]


def diff_entries(first_pass: TraitEntry, approved: TraitEntry) -> DiffResult:
    keys = aligned_keys(first_pass, approved)
    text_counts, text_changes = _compare(
        "text", slots(first_pass, keys), slots(approved)
    )
    fact_counts, fact_changes = _compare(
        "fact", facts(first_pass, keys), facts(approved)
    )
    before_ids = [finding.id for finding in first_pass.evidence.findings]
    after_ids = [finding.id for finding in approved.evidence.findings]
    before_rules, after_rules = _rules(first_pass), _rules(approved)
    alleles = _alleles(first_pass, approved)
    return DiffResult(
        trait_id=approved.id,
        texts=text_counts,
        facts=fact_counts,
        findings_rejected=[item for item in before_ids if item not in after_ids],
        findings_added=[item for item in after_ids if item not in before_ids],
        citations=_citations(first_pass, approved),
        alleles=alleles,
        alleles_changed=[
            check.rsid
            for check in alleles
            if check.studied_before is not None
            and check.studied_after is not None
            and check.studied_before != check.studied_after
        ],
        outcomes_changed=[
            genotype
            for genotype, outcome in before_rules.items()
            if genotype in after_rules and after_rules[genotype] != outcome
        ],
        changes=[*text_changes, *fact_changes],
    )


def aligned_keys(first_pass: TraitEntry, approved: TraitEntry) -> SectionKeys:
    """The first pass's paragraph names, with each paragraph whose title the
    approved entry dropped renamed after the next paragraph of the same block
    whose title is new. A retitle and an insertion in one block may pair the
    wrong two; the per-path listing shows it."""
    before, after = section_keys(first_pass), section_keys(approved)
    kept, taken = set(before.values()), set(after.values())
    lost: dict[str, list[str]] = {}
    new: dict[str, list[str]] = {}
    for slot, key in before.items():
        if key not in taken:
            lost.setdefault(_block(slot), []).append(slot)
    for slot, key in after.items():
        if key not in kept:
            new.setdefault(_block(slot), []).append(key)
    aligned = dict(before)
    for block, slots_lost in lost.items():
        for slot, key in zip(slots_lost, new.get(block, [])):
            aligned[slot] = key
    return aligned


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


def _block(slot: str) -> str:
    return slot.split("[", 1)[0]


def _citations(first_pass: TraitEntry, approved: TraitEntry) -> Citations:
    after = {finding.id: finding for finding in approved.evidence.findings}
    accurate = 0
    corrected: list[str] = []
    for finding in first_pass.evidence.findings:
        kept = after.get(finding.id)
        if kept is None:
            continue
        same = (kept.source_id, kept.locator, kept.quote) == (
            finding.source_id,
            finding.locator,
            finding.quote,
        )
        if same:
            accurate += 1
        else:
            corrected.append(finding.id)
    before_sections = [section for _, section in first_pass.sections()]
    after_sections = [section for _, section in approved.sections()]
    return Citations(
        findings=len(first_pass.evidence.findings),
        accurate=accurate,
        corrected=corrected,
        paragraphs_first_pass=len(before_sections),
        cited_first_pass=sum(bool(s.finding_ids) for s in before_sections),
        paragraphs_approved=len(after_sections),
        cited_approved=sum(bool(s.finding_ids) for s in after_sections),
    )


def _alleles(first_pass: TraitEntry, approved: TraitEntry) -> list[AlleleCheck]:
    rsids = [marker.rsid for marker in first_pass.markers]
    rsids += [marker.rsid for marker in approved.markers if marker.rsid not in rsids]
    checks: list[AlleleCheck] = []
    for rsid in rsids:
        before, after = first_pass.marker(rsid), approved.marker(rsid)
        studied_before, studied_after = _pair(before), _pair(after)
        effect_before = _effect(first_pass, rsid)
        effect_after = _effect(approved, rsid)
        verdict: AlleleVerdict
        if studied_before is None:
            verdict = "added"
        elif studied_after is None:
            verdict = "removed"
        elif (studied_before, effect_before) == (studied_after, effect_after):
            verdict = "unchanged"
        elif (_flip(studied_before), _flip(effect_before)) == (
            studied_after,
            effect_after,
        ):
            verdict = "reverse strand"
        else:
            verdict = "changed"
        checks.append(
            AlleleCheck(
                rsid=rsid,
                studied_before=studied_before,
                studied_after=studied_after,
                effect_before=effect_before,
                effect_after=effect_after,
                verdict=verdict,
            )
        )
    return checks


def _pair(marker: Marker | None) -> str | None:
    return None if marker is None else "/".join(sorted(marker.alleles))


def _effect(entry: TraitEntry, rsid: str) -> str:
    """The alleles the entry's findings on this marker report, as a set."""
    found = {
        finding.allele
        for finding in entry.evidence.findings
        if finding.rsid == rsid and finding.allele is not None
    }
    return "/".join(sorted(found))


def _flip(alleles: str) -> str:
    """The same allele set read on the other strand."""
    if not alleles:
        return alleles
    return "/".join(sorted(COMPLEMENT[allele] for allele in alleles.split("/")))
