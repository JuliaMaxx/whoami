"""Deterministic template drafter, the fallback when no model endpoint answers.

Contract used by ``run.py``::

    draft_entry(seed, resolved, alleles, sources, findings, *, provenance)
        -> TraitEntry

Builds a ``DraftContent`` from the findings alone (no invented facts: every
sentence names what the findings report, with "in the included research"), then
``assemble.assemble_entry`` turns it into a validated entry.

``plan_entry`` decides what the findings allow (the marker that decides, the
allele whose copies are counted, decision table or educational). The model
drafter puts the same plan in its prompt, so both drafters agree on the table.

A supporting finding sets the direction ("more copies, more likely") only when
its phenotype is the trait itself: the trait name or a synonym of the same
polarity occurs in it as a phrase (``phenotype.names_trait``); one shared word
("alcohol consumption") is not enough. "Lactose intolerance" is the opposite of
"lactose digestion ability", so a finding about it never decides that table."""

import re
from dataclasses import dataclass
from typing import Literal, cast

from backend.models.common import EvidenceLevel
from backend.models.trait import (
    EDUCATIONAL,
    Allele,
    Finding,
    Provenance,
    Source,
    Tone,
    TraitEntry,
    all_genotypes,
)

from .assemble import COMPLEMENT, assemble_entry
from .checks import LENGTH_TARGETS, strip_identifiers, word_count
from .phenotype import names_trait
from .types import (
    DraftContent,
    DraftMeaning,
    DraftOutcome,
    DraftRule,
    DraftSection,
    ResolvedMarker,
    Seed,
)

Strategy = Literal["decision_table", "educational"]

OUTCOME_KEYS = {0: "no_copies", 1: "one_copy", 2: "two_copies"}
COPIES = {0: "no copy", 1: "one copy", 2: "two copies"}
LABELS: dict[Tone, str] = {
    "likely": "Likely",
    "less_likely": "Less likely",
    "uncertain": "Uncertain",
}
NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight"]
SUPPORT_ORDER = {"supports": 0, "contradicts": 1, "context": 2}
FORWARD_STRAND = (
    "Results are shown only when the file's position confirms the genome build "
    "and alleles are reported on the forward strand."
)
NOT_ADVICE = "Educational, not medical advice."
# "dominant" or "dominantly" as a word of its own: not "codominant",
# "co-dominant", "semi-dominant" or "predominantly".
DOMINANT = re.compile(r"(?<![\w-])dominant(?:ly)?\b")
NOT_DOMINANT = re.compile(
    r"\b(?:not|non|never|neither|nor|incompletely|partially)\s+dominant|recessive"
)


@dataclass(frozen=True)
class Plan:
    """What the findings allow: the marker that decides and the allele counted."""

    strategy: Strategy
    primary: str
    effect: dict[str, Allele]  # per marker: the allele whose copies are counted
    support: dict[str, list[Finding]]  # per marker: supporting findings with allele
    dominant: bool  # a supporting statement for the primary marker says "dominant"

    def tone(self, copies: int) -> Tone:
        if copies == 0:
            return "less_likely"
        if copies == 2 or self.dominant:
            return "likely"
        return "uncertain"

    def genotypes(self, rsid: str, alleles: dict[str, list[Allele]]) -> list[str]:
        """The three genotypes of a marker, fewest copies of the counted allele
        first, letters in sorted order."""
        effect = self.effect[rsid]
        return sorted(all_genotypes(alleles[rsid]), key=lambda g: (g.count(effect), g))


def plan_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    findings: list[Finding],
) -> Plan:
    """The primary marker is the first seed marker that is resolved and has a
    supporting finding naming an allele for the trait itself (then any resolved
    marker with one); without such a finding anywhere the entry is educational."""
    if not resolved:
        raise ValueError("nothing to draft: no marker was resolved")
    support = {
        rsid: [
            finding
            for finding in findings
            if finding.rsid == rsid and sets_direction(finding, seed)
            # an allele that is not on the studied pair cannot be counted
            if finding.allele in alleles[rsid]
            or COMPLEMENT[str(finding.allele)] in alleles[rsid]
        ]
        for rsid in resolved
    }
    effect = {rsid: _effect_allele(alleles[rsid], support[rsid]) for rsid in resolved}
    order = [rsid for rsid in seed.rsids if rsid in resolved]
    order += [rsid for rsid in resolved if rsid not in order]
    primary = next((rsid for rsid in order if support[rsid]), order[0])
    return Plan(
        strategy="decision_table" if support[primary] else "educational",
        primary=primary,
        effect=effect,
        support=support,
        dominant=any(says_dominant(f.statement) for f in support[primary]),
    )


def says_dominant(statement: str) -> bool:
    """The statement calls the effect dominant: the whole word, not negated and
    not next to "recessive"."""
    text = statement.casefold()
    return bool(DOMINANT.search(text)) and not NOT_DOMINANT.search(text)


def phenotype_matches(phenotype: str | None, seed: Seed) -> bool:
    """The phenotype is the trait: same polarity as the trait name, and the
    name or a synonym of that same polarity occurs in it as a phrase."""
    return names_trait(phenotype, seed.name, seed.trait_terms)


def sets_direction(finding: Finding, seed: Seed) -> bool:
    """A supporting finding that names an allele for the trait itself."""
    return (
        finding.support == "supports"
        and finding.allele is not None
        and phenotype_matches(finding.phenotype, seed)
    )


def why_educational(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    findings: list[Finding],
) -> list[str]:
    """For an entry the plan makes educational, one note per marker: the
    finding that came closest to setting the direction and the rule it missed.
    Empty when the plan has a decision table."""
    if not resolved or plan_entry(seed, resolved, alleles, findings).strategy != (
        "educational"
    ):
        return []
    notes = []
    for rsid in resolved:
        mine = [f for f in findings if f.rsid == rsid]
        supporting = [f for f in mine if f.support == "supports"]
        named = [f for f in supporting if f.allele]
        context = [f for f in mine if f.support == "context" and f.allele]
        papers = [f for f in mine if not f.source_id.startswith("dbsnp_")]
        if named:
            first = named[0]
            if phenotype_matches(first.phenotype, seed):
                reason = (
                    f"{first.id} names allele {first.allele}, which is not on the "
                    f"studied pair {'/'.join(alleles[rsid])}"
                )
            else:
                reason = (
                    f"{first.id} names allele {first.allele}, but its phenotype "
                    f"{first.phenotype or '(none)'!r} does not name the trait in its "
                    "own direction; if it does, add the phrase to the seed's "
                    "phenotype_terms"
                )
        elif supporting:
            reason = (
                f"{supporting[0].id} supports the trait but names no allele; if its "
                'paper names one by another name ("*1F"), add it to the seed\'s '
                "allele_aliases"
            )
        elif context:
            reason = (
                f"{context[0].id} names allele {context[0].allele} but is context, "
                "not evidence for the trait (see the warnings above for why)"
            )
        elif papers:
            reason = (
                f"{len(papers)} finding(s) from papers mention it, none supports the "
                "trait"
            )
        else:
            reason = "no included paper reports it"
        notes.append(f"educational: {rsid}: {reason}")
    return notes


def _effect_allele(pair: list[Allele], support: list[Finding]) -> Allele:
    """The allele the first supporting finding names, on the forward strand of
    the studied pair; the alternate allele when no finding names one."""
    for finding in support:
        letter = finding.allele
        if letter is None:
            continue
        if letter in pair:
            return letter
        flipped = cast(Allele, COMPLEMENT[letter])
        if flipped in pair:
            return flipped
    return pair[1]


def draft_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    *,
    provenance: Provenance,
) -> TraitEntry:
    plan = plan_entry(seed, resolved, alleles, findings)
    content = draft_content(seed, resolved, alleles, sources, findings, plan)
    return assemble_entry(
        seed, resolved, alleles, sources, findings, content, provenance
    )


def draft_content(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    plan: Plan,
) -> DraftContent:
    trait = _trait_phrase(seed)
    decides = plan.strategy == "decision_table"
    by_source = {source.id: source for source in sources}
    by_rsid = {
        rsid: [finding.id for finding in findings if finding.rsid == rsid]
        for rsid in resolved
    }
    ordered = public_findings(findings, resolved)
    primary = resolved[plan.primary]
    allele = plan.effect[plan.primary]
    supporting = [f.id for f in plan.support[plan.primary]] or [ordered[0].id]
    pair = "/".join(alleles[plan.primary])

    simple = _sections(
        "What the included research reports",
        f"For {trait}, the included research reports the following.",
        [(_reported(finding), [finding.id]) for finding in ordered],
        [
            "This entry explains those findings; it does not predict how strongly "
            "anyone is affected.",
            "It is educational, not medical advice.",
        ],
    )
    genetic = _sections(
        "The markers",
        "",
        [
            (
                _marker_sentence(rsid, marker, alleles, plan),
                [f.id for f in ordered if f.rsid == rsid]
                or by_rsid[rsid][:1]
                or [ordered[0].id],
            )
            for rsid, marker in resolved.items()
        ],
        (
            [
                "If the primary marker cannot be read, the result stays unavailable.",
                "Genotypes are read on the forward strand of the reference genome.",
                "Nothing is scored; the table only counts copies of one allele.",
            ]
            if decides
            else [
                "Genotypes are read on the forward strand of the reference genome.",
                "Nothing is scored, and no genotype is turned into a result.",
            ]
        ),
    )
    technical = _sections(
        "Evidence in detail",
        "",
        [(_evidence_sentence(finding, by_source), [finding.id]) for finding in ordered],
        [
            "Each statement names the study and the part of it where it is reported.",
            "Nothing beyond these statements is claimed here.",
            "The texts are educational, not medical advice.",
        ],
    )
    spotlight = _sections(
        "The included sources",
        "",
        _source_sentences(ordered, by_source),
        [
            "Each source links to the place where it was published.",
            "No source beyond the included research is used.",
        ],
    )
    if decides:
        practical = (
            f"Treat this result as a description of what the included studies "
            f"report about {trait}, not as a prediction of how strongly you are "
            "affected. Nothing here is medical advice; your own experience and a "
            "clinician's view matter more than a single genotype."
        )
    else:
        practical = (
            f"The included studies do not support a personal outcome for {trait} "
            "from any single genotype, so this entry only explains the markers. "
            "Nothing here is medical advice; your own experience and a clinician's "
            "view matter more than a genotype."
        )

    others = len(resolved) - 1
    further = f" plus {_few(others)} further marker{'s' if others > 1 else ''}"
    short = f"This trait reads {plan.primary} {_gene(primary)} (alleles {pair})"
    reads = [f"{short}{further if others else ''};", f"{short};"]
    extras = [
        NOT_ADVICE,
        "Nothing is scored.",
        "Severity is not predicted.",
        "Other genes are not modelled.",
    ]
    if decides:
        technical_summary = _fit(
            [
                f"{head} the included research reports {tail}"
                for head in reads
                for tail in (
                    f"the {allele} allele for {trait}.",
                    f"its {allele} allele.",
                )
            ],
            extras,
            "technical_summary",
        )
        simple_summary = (
            f"The outcome counts copies of the {allele} allele at {plan.primary} in "
            "the included studies."
        )
        model_limit = (
            f"This result is based on one marker, {plan.primary} {_gene(primary)}. "
            f"It counts copies of the {allele} allele reported in the included "
            "research and does not model other genes, non-genetic factors, "
            "severity or risk."
        )
        outcomes = _outcomes(seed, plan, supporting)
    else:
        technical_summary = _fit(
            [
                f"{head} no included study supports {tail}; nothing is derived."
                for head in reads
                for tail in (f"an allele of it for {trait}", "an allele of it")
            ],
            extras,
            "technical_summary",
        )
        simple_summary = (
            "No personal outcome is derived; the markers are explained from the "
            "included research."
        )
        model_limit = (
            f"This entry explains {_few(len(resolved))} marker"
            f"{'s' if len(resolved) > 1 else ''} from the included research and "
            "derives no personal outcome; it does not model other genes, "
            "non-genetic factors, severity or risk."
        )
        outcomes = [_educational_outcome(seed, [f.id for f in ordered])]
    level, rationale = _evidence(plan, by_source, trait)
    genes = list(dict.fromkeys(m.gene for m in resolved.values() if m.gene))
    marker_word = f"marker{'s' if len(resolved) > 1 else ''}"
    return DraftContent(
        description=(
            f"This trait describes what the included research reports about "
            f"{trait} and its {' and '.join(genes) + ' ' if genes else ''}"
            f"{marker_word}."
        ),
        simple_summary=simple_summary,
        technical_summary=technical_summary,
        model_limit_summary=model_limit,
        simple=simple,
        genetic=genetic,
        technical=technical,
        practical_takeaway=[
            DraftSection(
                title="What to do with this",
                body=practical,
                finding_ids=supporting if decides else [f.id for f in ordered],
            )
        ],
        research_spotlight=spotlight,
        evidence_level=level,
        evidence_rationale=rationale,
        keywords=_keywords(seed, resolved),
        marker_summaries={
            rsid: _marker_summary(rsid, marker, alleles, plan, trait)
            for rsid, marker in resolved.items()
        },
        marker_finding_ids={rsid: ids for rsid, ids in by_rsid.items() if ids},
        genotype_meanings=_meanings(seed, resolved, alleles, plan),
        strategy=plan.strategy,
        primary_marker=plan.primary if decides else None,
        rules=(
            [
                DraftRule(
                    genotype=genotype, outcome=OUTCOME_KEYS[genotype.count(allele)]
                )
                for genotype in plan.genotypes(plan.primary, alleles)
            ]
            if decides
            else []
        ),
        outcomes=outcomes,
        limitations=_limitations(plan, findings, trait),
    )


def _trait_phrase(seed: Seed) -> str:
    """The trait name as it reads inside a sentence; digits would be numbers in
    outcome texts, so such a name becomes "this trait"."""
    name = seed.name.strip()
    if any(char.isdigit() for char in strip_identifiers(name)):
        return "this trait"
    return name.lower()


def _few(number: int) -> str:
    """A count for the summaries, which allow no quantity beyond "two"."""
    return NUMBERS[number] if number <= 2 else "several"


def _gene(marker: ResolvedMarker) -> str:
    return f"in {marker.gene}" if marker.gene else "in an intergenic region"


def _fit(candidates: list[str], extras: list[str], target: str) -> str:
    """The first candidate (longest wording first) that lands within its length
    target once optional sentences are appended, in order, without
    overshooting; when none does, the one closest to the target."""
    low, high = LENGTH_TARGETS[target]
    best, best_gap = candidates[0], -1
    for text in candidates:
        for extra in extras:
            if word_count(text) >= low:
                break
            if word_count(text) + word_count(extra) <= high:
                text = f"{text} {extra}"
        count = word_count(text)
        gap = max(low - count, count - high, 0)
        if gap == 0:
            return text
        if best_gap < 0 or gap < best_gap:
            best, best_gap = text, gap
    return best


def _sections(
    title: str,
    lead: str,
    items: list[tuple[str, list[str]]],
    extras: list[str],
) -> list[DraftSection]:
    """One section: sentences (each tied to finding ids) packed in order until
    the length target is reached; what does not fit is left to the evidence
    list and the curator, never continued into "(continued)" sections."""
    _, high = LENGTH_TARGETS["section"]
    body = lead
    ids: list[str] = []
    for sentence, finding_ids in items:
        if ids and word_count(body) + word_count(sentence) > high:
            break
        body = f"{body} {sentence}".strip()
        ids.extend(i for i in finding_ids if i not in ids)
    return [
        DraftSection(title=title, body=_fit([body], extras, "section"), finding_ids=ids)
    ]


def public_findings(
    findings: list[Finding], resolved: dict[str, ResolvedMarker]
) -> list[Finding]:
    """The findings the public texts cite: those for the entry's own markers
    that support or contradict, supporting first; without any, the findings
    about the markers (the RefSNP record at least). A paper about another
    marker or trait stays in the evidence list only."""
    about = [finding for finding in findings if finding.rsid in resolved]
    evidence = [finding for finding in about if finding.support != "context"]
    chosen = evidence or about or findings[:1]
    return sorted(chosen, key=lambda f: SUPPORT_ORDER[f.support])


def _reported(finding: Finding) -> str:
    if finding.support == "contradicts":
        return f"A contradicting finding: {finding.statement}"
    return finding.statement


def _evidence_sentence(finding: Finding, by_source: dict[str, Source]) -> str:
    source = by_source.get(finding.source_id)
    name = source.name if source else finding.source_id
    text = f"{name}, {finding.locator}: {finding.statement}"
    if finding.population:
        text += f" Population: {finding.population}."
    return text


def _source_sentences(
    ordered: list[Finding], by_source: dict[str, Source]
) -> list[tuple[str, list[str]]]:
    """One sentence per source, built from its first finding."""
    items: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for finding in ordered:
        source = by_source.get(finding.source_id)
        if source is None or source.id in seen:
            continue
        seen.add(source.id)
        items.append(
            (
                f"{source.name} ({source.reference}) reports: {finding.statement}",
                [finding.id],
            )
        )
    return items


def _marker_sentence(
    rsid: str, marker: ResolvedMarker, alleles: dict[str, list[Allele]], plan: Plan
) -> str:
    first, second = alleles[rsid]
    head = f"{rsid} {_gene(marker)} is read with the alleles {first} and {second};"
    if plan.strategy == "decision_table" and rsid == plan.primary:
        return (
            f"{head} copies of its {plan.effect[rsid]} allele, the allele the "
            "included research reports, decide the outcome."
        )
    if plan.strategy == "decision_table":
        return f"{head} it is shown for context, and no outcome is derived from it."
    return (
        f"{head} it is explained from the included research, and no outcome is "
        "derived from it."
    )


def _marker_summary(
    rsid: str,
    marker: ResolvedMarker,
    alleles: dict[str, list[Allele]],
    plan: Plan,
    trait: str,
) -> str:
    first, second = alleles[rsid]
    head = f"{rsid} {_gene(marker)} is read with the alleles {first} and {second};"
    if plan.support[rsid]:
        return (
            f"{head} the included research reports its {plan.effect[rsid]} allele "
            f"for {trait}."
        )
    return (
        f"{head} the included research lists it for context and supports no "
        f"allele of it for {trait}."
    )


def _meanings(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    plan: Plan,
) -> list[DraftMeaning]:
    trait = _trait_phrase(seed)
    meanings: list[DraftMeaning] = []
    for rsid in resolved:
        allele = plan.effect[rsid]
        decides = plan.strategy == "decision_table" and rsid == plan.primary
        for genotype in plan.genotypes(rsid, alleles):
            copies = genotype.count(allele)
            count = COPIES[copies].capitalize()
            if plan.support[rsid]:
                meaning = (
                    f"{count} of the {allele} allele of {rsid}, the allele the "
                    f"included research reports for {trait}."
                )
            else:
                meaning = (
                    f"{count} of the {allele} allele of {rsid}; no included study "
                    f"supports an allele of this marker for {trait}, so it is "
                    "shown for context only."
                )
            outcome = OUTCOME_KEYS[copies] if decides else None
            if decides:
                effect = f"Reported effect {LABELS[plan.tone(copies)].lower()}"
                if copies == 1 and plan.dominant:
                    effect += " (one copy counts)"
            elif plan.strategy == "decision_table":
                effect = "Context only; no outcome derived"
            else:
                effect = "Explained only; no outcome derived"
            meanings.append(
                DraftMeaning(
                    rsid=rsid,
                    genotype=genotype,
                    meaning=meaning,
                    effect=effect,
                    outcome=outcome,
                )
            )
    return meanings


def _outcomes(seed: Seed, plan: Plan, finding_ids: list[str]) -> list[DraftOutcome]:
    """Three outcomes keyed by copies of the counted allele. No digits, nothing
    beyond "the included studies report this allele", always the included
    wording."""
    trait = _trait_phrase(seed)
    rsid, allele = plan.primary, plan.effect[plan.primary]
    headline_tooltips = {
        0: (
            f"Your {rsid} genotype has no copy of the {allele} allele, the allele "
            f"the included research reports for {trait}. Other genes and "
            "non-genetic factors are not modelled here."
        ),
        1: (
            f"Your {rsid} genotype has one copy of the {allele} allele reported "
            f"for {trait}; a supporting study describes the effect as dominant, "
            "so one copy counts in the included research."
            if plan.dominant
            else f"Your {rsid} genotype has one copy of the {allele} allele reported "
            f"for {trait}; the included studies do not settle whether one copy "
            "is enough. No severity is predicted."
        ),
        2: (
            f"Your {rsid} genotype has two copies of the {allele} allele reported "
            f"for {trait} in the included research. How strongly anyone is "
            "affected is not predicted here."
        ),
    }
    reports = f"The included studies report the {allele} allele of {rsid} for {trait}"
    summaries = {
        0: (
            f"{reports}; your genotype carries no copy, so the reported effect is "
            "less likely."
        ),
        1: (
            f"{reports} and describe its effect as dominant, so one copy counts."
            if plan.dominant
            else f"{reports} but do not settle whether one copy is enough to matter."
        ),
        2: (
            f"{reports}; your genotype carries two copies, the most this marker "
            "can hold."
        ),
    }
    outcomes: list[DraftOutcome] = []
    for copies in (0, 1, 2):
        tone = plan.tone(copies)
        count = COPIES[copies]
        outcomes.append(
            DraftOutcome(
                key=OUTCOME_KEYS[copies],
                tone=tone,
                label=LABELS[tone],
                headline=(
                    f"You carry {count} of the reported {allele} allele at {rsid}."
                ),
                headline_tooltip=headline_tooltips[copies],
                card_tooltip=(
                    f"For {trait}, your file shows {count} of the {allele} allele at "
                    f"{rsid} reported in the included research; the result is "
                    "educational, not medical advice."
                ),
                outcome_summary=summaries[copies],
                finding_ids=finding_ids,
            )
        )
    return outcomes


def _educational_outcome(seed: Seed, finding_ids: list[str]) -> DraftOutcome:
    trait = _trait_phrase(seed)
    return DraftOutcome(
        key=EDUCATIONAL,
        tone="uncertain",
        label="Educational",
        headline="This trait is explained, not predicted, from the included research.",
        headline_tooltip=(
            "No included study names an allele that supports a personal outcome "
            f"for {trait}, so this entry explains the markers and the included "
            "findings without deriving a result."
        ),
        card_tooltip=(
            f"For {trait}, the markers are explained from the included research, "
            "but no personal outcome is derived from a genotype."
        ),
        outcome_summary=(
            "This entry describes what the included studies report about the "
            f"markers of {trait} without turning any genotype into a personal "
            "result."
        ),
        finding_ids=finding_ids,
    )


def _evidence(
    plan: Plan, by_source: dict[str, Source], trait: str
) -> tuple[EvidenceLevel, str]:
    """Strong: supporting findings from two or more sources; moderate: one
    source; limited: none."""
    names = list(
        dict.fromkeys(
            by_source[f.source_id].name if f.source_id in by_source else f.source_id
            for support in plan.support.values()
            for f in support
        )
    )
    if len(names) >= 2:
        listed = ", ".join(names[:-1]) + f" and {names[-1]}"
        count = NUMBERS[len(names)] if len(names) < len(NUMBERS) else str(len(names))
        return (
            "strong",
            f"Supporting findings for {trait} come from {count} included sources: "
            f"{listed}.",
        )
    if names:
        return (
            "moderate",
            f"Supporting findings for {trait} come from one included source, "
            f"{names[0]}; no second included source replicates them.",
        )
    return (
        "limited",
        f"No included finding supports an allele of a marker for {trait}; the "
        "entry explains the markers without deriving an outcome.",
    )


def _keywords(seed: Seed, resolved: dict[str, ResolvedMarker]) -> list[str]:
    words = [w.lower() for w in seed.name.split() if len(w) > 2]
    genes = [marker.gene for marker in resolved.values() if marker.gene]
    return list(
        dict.fromkeys([*words, *seed.keywords, *seed.synonyms, *resolved, *genes])
    )


def _limitations(plan: Plan, findings: list[Finding], trait: str) -> list[str]:
    populations = list(dict.fromkeys(f.population for f in findings if f.population))
    if populations:
        population = (
            f"The included studies report their populations as: "
            f"{'; '.join(populations)}. The findings may not generalize to everyone."
        )
    else:
        population = (
            "The included findings do not state the populations studied, so how "
            "far they generalize is unknown."
        )
    if plan.strategy == "educational":
        return [
            "No personal outcome is derived; the markers are explained from the "
            "included research only.",
            population,
            "No probability, severity or percentage is predicted.",
            FORWARD_STRAND,
        ]
    allele = plan.effect[plan.primary]
    return [
        f"The outcome rests on a single marker, {plan.primary}; other markers, "
        "other genes and non-genetic factors are not modelled.",
        f"No probability, severity or percentage is predicted; the outcome only "
        f"counts copies of the {allele} allele reported in the included research.",
        population,
        f"Carrying the {allele} allele does not guarantee {trait}, and not carrying "
        "it does not exclude it.",
        FORWARD_STRAND,
    ]
