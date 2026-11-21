"""Merge the deterministic facts with drafted content into one ``TraitEntry``.

Markers, placements and alleles come from RefSNP; sources and findings from the
acquisition; only the texts, meanings and the decision table come from a drafter."""

from collections import defaultdict
from typing import cast

from backend.models.trait import (
    EDUCATIONAL,
    UNAVAILABLE,
    Allele,
    DecisionTable,
    Educational,
    Evidence,
    Finding,
    GenotypeMeaning,
    Layers,
    Marker,
    Outcome,
    Provenance,
    Rule,
    Section,
    Source,
    Texts,
    TraitEntry,
)

from .types import DraftContent, DraftSection, ResolvedMarker, Seed

COMPLEMENT: dict[str, str] = {"A": "T", "T": "A", "C": "G", "G": "C"}


def default_alleles(resolved: ResolvedMarker) -> list[Allele]:
    """The reference allele and the most frequent alternate."""
    reference = resolved.reference_allele
    major = next(allele for allele in resolved.alleles if allele != reference)
    return [reference, major]


def palindromic_warning(rsid: str, pair: list[Allele]) -> str | None:
    """A/T and C/G pairs read the same on both strands: orientation is unsure."""
    if set(pair) in ({"A", "T"}, {"C", "G"}):
        return (
            f"{rsid}: the studied alleles {'/'.join(pair)} are an A/T or C/G pair, "
            "so a reverse-strand report cannot be told from the letters; check the "
            "orientation against the source."
        )
    return None


def studied_alleles(
    resolved: ResolvedMarker, declared_allele: str | None
) -> tuple[list[Allele], str | None]:
    """The reference allele plus the allele the literature reports.

    ``resolved.alleles`` lists the reference first and the alternates by
    frequency. A reported allele that is only a complement of the common
    alternate is a reverse-strand report: the forward letter is used and a
    warning returned. Anything else that is not at the site is an error.
    An A/T or C/G pair always comes with a warning."""
    pair, warning = _studied_alleles(resolved, declared_allele)
    warnings = [w for w in (warning, palindromic_warning(resolved.rsid, pair)) if w]
    return pair, " ".join(warnings) or None


def _studied_alleles(
    resolved: ResolvedMarker, declared_allele: str | None
) -> tuple[list[Allele], str | None]:
    alleles = list(resolved.alleles)
    reference = resolved.reference_allele
    major = next(allele for allele in alleles if allele != reference)
    if declared_allele is None:
        return [reference, major], None
    letter = declared_allele.strip().upper()
    if letter not in COMPLEMENT:
        raise ValueError(f"{resolved.rsid}: {letter!r} is not a single nucleotide")
    allele = cast(Allele, letter)
    flipped = cast(Allele, COMPLEMENT[allele])
    warning = (
        f"{resolved.rsid}: the literature reports allele {allele}; on the forward "
        f"strand this site is {'/'.join(alleles)}, so {flipped} (the complement) "
        "is used. Check that the source reported the reverse strand."
    )
    if allele == reference:
        return [reference, major], None
    if allele == major:
        return [reference, allele], None
    if allele in alleles:  # a rare alternate; the complement may be the real one
        # rs4988235 is G/A/T/C: "C" (the paper's -13910C) is the reference G
        # on the reverse strand, not the rare C.
        if flipped in (major, reference):
            return [reference, major], warning
        return [reference, allele], None
    if flipped in alleles:
        other = major if flipped == reference else flipped
        return [reference, other], warning
    raise ValueError(
        f"{resolved.rsid}: allele {allele} is neither at this site "
        f"({'/'.join(alleles)}) nor the complement of one"
    )


def unavailable_outcome(seed: Seed) -> Outcome:
    return Outcome(
        tone="uncertain",
        label="Unavailable",
        headline="This trait could not be checked in your file.",
        headline_tooltip=(
            "The marker that decides this trait was not in the file, had no call, "
            "or could not be matched to a known genome position."
        ),
        card_tooltip=(
            f"For {seed.name.lower()}, the marker that decides the outcome could "
            "not be read from your file."
        ),
        outcome_summary=(
            "Nothing about this trait is inferred when its primary marker cannot be "
            "read; the included research is shown for context only."
        ),
    )


def educational_outcome(seed: Seed) -> Outcome:
    return Outcome(
        tone="uncertain",
        label="Educational",
        headline=f"{seed.name} is explained, not predicted.",
        headline_tooltip=(
            "The included research does not support reading a personal outcome "
            "from a single genotype, so this entry only explains the markers."
        ),
        card_tooltip=(
            f"For {seed.name.lower()}, the markers are explained but no personal "
            "outcome is derived in the included research."
        ),
        outcome_summary=(
            "This entry describes what the included studies report about its "
            "markers without turning a genotype into a personal result."
        ),
    )


def _sections(items: list[DraftSection]) -> list[Section]:
    return [
        Section(title=item.title, body=item.body, finding_ids=item.finding_ids)
        for item in items
    ]


def assemble_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    content: DraftContent,
    provenance: Provenance,
) -> TraitEntry:
    """Raises ``pydantic.ValidationError`` when the drafted content is incomplete."""
    by_rsid: dict[str, list[str]] = defaultdict(list)
    for finding in findings:
        if finding.rsid:
            by_rsid[finding.rsid].append(finding.id)
    meanings: dict[str, list[GenotypeMeaning]] = defaultdict(list)
    for meaning in content.genotype_meanings:
        meanings[meaning.rsid.lower()].append(
            GenotypeMeaning(
                genotype=meaning.genotype,
                meaning=meaning.meaning,
                effect=meaning.effect,
                outcome=meaning.outcome,
            )
        )
    fallback_ids = [findings[0].id] if findings else []
    markers = [
        Marker(
            rsid=rsid,
            gene=reference.gene or "intergenic region",
            summary=content.marker_summaries.get(rsid)
            or f"{rsid} is a marker the included research reports for {seed.name}.",
            alleles=alleles[rsid],
            placements=reference.placements,
            genotype_meanings=meanings.get(rsid, []),
            finding_ids=content.marker_finding_ids.get(rsid)
            or by_rsid.get(rsid)
            or fallback_ids,
        )
        for rsid, reference in resolved.items()
    ]
    outcomes = {
        item.key: Outcome(
            tone=item.tone,
            label=item.label,
            headline=item.headline,
            headline_tooltip=item.headline_tooltip,
            card_tooltip=item.card_tooltip,
            outcome_summary=item.outcome_summary,
            finding_ids=item.finding_ids,
        )
        for item in content.outcomes
    }
    interpretation: DecisionTable | Educational
    if content.strategy == "decision_table":
        outcomes.setdefault(UNAVAILABLE, unavailable_outcome(seed))
        interpretation = DecisionTable(
            strategy="decision_table",
            primary_marker=content.primary_marker or next(iter(resolved)),
            rules=[
                Rule(genotype=rule.genotype, outcome=rule.outcome)
                for rule in content.rules
            ],
            outcomes=outcomes,
        )
    else:
        interpretation = Educational(
            strategy="educational",
            outcomes={
                EDUCATIONAL: outcomes.get(EDUCATIONAL, educational_outcome(seed))
            },
        )
    texts = Texts(
        description=content.description,
        simple_summary=content.simple_summary,
        technical_summary=content.technical_summary,
        model_limit_summary=content.model_limit_summary,
        layers=Layers(
            simple=_sections(content.simple),
            genetic=_sections(content.genetic),
            technical=_sections(content.technical),
        ),
        practical_takeaway=_sections(content.practical_takeaway),
        research_spotlight=_sections(content.research_spotlight),
    )
    keywords = list(dict.fromkeys([*content.keywords, *seed.keywords]))
    return TraitEntry(
        id=seed.trait_id,
        name=seed.name,
        category=seed.category,
        keywords=keywords,
        evidence_level=content.evidence_level,
        evidence_rationale=content.evidence_rationale,
        texts=texts,
        markers=markers,
        interpretation=interpretation,
        evidence=Evidence(sources=sources, findings=findings),
        limitations=content.limitations,
        provenance=provenance,
    )
