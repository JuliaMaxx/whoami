"""Deterministic template drafter, the fallback when no model endpoint answers.

Contract used by ``run.py``::

    draft_entry(seed, resolved, alleles, sources, findings, *, provenance)
        -> TraitEntry

Builds a ``DraftContent`` from the findings alone (no invented facts: every
sentence names what the findings report, with "in the research"), then
``assemble.assemble_entry`` turns it into a validated entry.

``plan_entry`` turns the curator's declaration (``seed.effect``: marker,
allele, a short result per genotype, paper) into the table: a decision table
counting copies of the declared allele when its marker resolved and the
allele is at the site, an educational entry otherwise. Findings never decide
the direction; they are cited. The model drafter uses the same plan, so both
drafters agree on the table.

The curator's results are the outcomes' labels; what one copy means (the
reading) follows from them. Card tooltips and the deciding marker's genotype
meanings are always built here from the results and the final headlines."""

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

from .acquire import names_trait_word, trait_words
from .assemble import COMPLEMENT, assemble_entry
from .checks import DECLARED_LOCATOR, PICKED_NOTE, strip_identifiers
from .findings import citation_name, names_marker, source_id_of
from .types import (
    Document,
    DraftContent,
    DraftMeaning,
    DraftOutcome,
    DraftRule,
    DraftSection,
    Effect,
    Inheritance,
    ResolvedMarker,
    Result,
    Results,
    Seed,
)

Strategy = Literal["decision_table", "educational"]

OUTCOME_KEYS = {0: "no_copies", 1: "one_copy", 2: "two_copies"}
COPIES = {0: "no copy", 1: "one copy", 2: "two copies"}
NUMBERS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight"]
SUPPORT_ORDER = {"supports": 0, "contradicts": 1, "context": 2}
FORWARD_STRAND = (
    "Results are shown only when the file's position confirms the genome build "
    "and alleles are reported on the forward strand."
)
NOT_ADVICE = "Educational, not medical advice."
MAX_SECTION_ITEMS = 3  # finding sentences in one template paragraph
GWAS_LOCATOR = "GWAS Catalog association"  # how association findings start
Rating = tuple[EvidenceLevel, str]  # an evidence level and its note
NO_RESULTS = "enter a result for each genotype of the declared effect"
# What one copy of the counted allele means, by the reading of the results.
ONE_COPY: dict[Inheritance, Tone] = {
    "dominant": "likely",
    "recessive": "less_likely",
    "unclear": "uncertain",
}
# The template's genetic layer opens with how the copies make the result.
READING_SENTENCE: dict[Inheritance, str] = {
    "dominant": "This trait counts how many of your two copies carry the letter "
    "{allele}; one copy is enough to give the same result as two.",
    "recessive": "This trait counts how many of your two copies carry the letter "
    "{allele}; only two copies change the result, and one copy gives the same "
    "result as none.",
    "unclear": "This trait counts how many of your two copies carry the letter "
    "{allele}, and each copy can change the result.",
}


@dataclass(frozen=True)
class Plan:
    """The table the declaration allows: the marker that decides, the allele
    counted and the curator's result per genotype."""

    strategy: Strategy
    primary: str
    effect: dict[str, Allele]  # per marker: the allele whose copies are counted
    # The deciding marker's supporting findings that name the counted allele,
    # the curator's declaration first; empty for every other marker.
    support: dict[str, list[Finding]]
    results: Results | None = None  # always set for a decision table

    @property
    def inheritance(self) -> Inheritance:
        """What one copy means: computed from the results, never stored."""
        return self.results.reading if self.results is not None else "unclear"

    def result(self, copies: int) -> Result:
        assert self.results is not None, "an educational plan has no results"
        return self.results.by_key()[OUTCOME_KEYS[copies]]

    def tone(self, copies: int) -> Tone:
        if copies == 2:
            return "likely"
        if copies == 0:
            return "less_likely"
        return ONE_COPY[self.inheritance]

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
    """A decision table when the seed declares an effect whose marker resolved
    and whose allele (or, on a reverse-strand report, its complement) is on the
    studied pair; otherwise educational. The supporting findings that name
    the counted allele are cited, the declaration first."""
    if not resolved:
        raise ValueError("nothing to draft: no marker was resolved")
    declared = seed.effect
    if declared is not None and declared.results is None:
        raise ValueError(NO_RESULTS)
    counted = (
        on_pair(declared.allele, alleles[declared.rsid])
        if declared is not None and declared.rsid in resolved
        else None
    )
    order = [rsid for rsid in seed.marker_rsids if rsid in resolved]
    order += [rsid for rsid in resolved if rsid not in order]
    effect = {rsid: alleles[rsid][1] for rsid in resolved}
    support: dict[str, list[Finding]] = {rsid: [] for rsid in resolved}
    if declared is None or counted is None:
        return Plan(
            strategy="educational", primary=order[0], effect=effect, support=support
        )
    primary = declared.rsid
    effect[primary] = counted
    agreeing = [
        finding
        for finding in findings
        if finding.rsid == primary
        and finding.support == "supports"
        and finding.allele is not None
        and on_pair(finding.allele, alleles[primary]) == counted
    ]
    support[primary] = sorted(agreeing, key=lambda f: f.locator != DECLARED_LOCATOR)
    return Plan(
        strategy="decision_table",
        primary=primary,
        effect=effect,
        support=support,
        results=declared.results,
    )


def on_pair(letter: str, pair: list[Allele]) -> Allele | None:
    """The letter on the forward strand of the studied pair: itself, else its
    complement (a reverse-strand report), else None."""
    if letter in pair:
        return cast(Allele, letter)
    flipped = COMPLEMENT.get(letter)
    return cast(Allele, flipped) if flipped in pair else None


def declared_finding(
    effect: Effect,
    finding_id: str,
    sources: list[Source],
    pair: list[Allele] | None = None,
    picked: str | None = None,
) -> Finding | None:
    """The curator's declaration as a supporting finding of its paper, so the
    outcomes have something to cite; None when no source carries the paper's
    PMID (it was not fetched, or no PMID is known), which the checks report.
    ``picked`` is the PMID the run chose when the curator gave none; the
    statement then says so. With the studied ``pair`` the finding names the
    counted, forward-strand letter."""
    pmid = effect.pmid or picked
    if pmid is None or effect.results is None:
        return None
    source = next(
        (s for s in sources if s.id == f"pmid_{pmid}"),
        next((s for s in sources if s.pmid == pmid), None),
    )
    if source is None:
        return None
    counted = on_pair(effect.allele, pair) if pair else None
    allele = counted or effect.allele
    named = f"allele {allele} of {effect.rsid}"
    if allele != effect.allele:
        named += f" (declared as {effect.allele}, the reverse strand)"
    statement = f"Curator-declared effect: {named}; {results_line(effect.results)}."
    if effect.pmid is None:
        statement += " The paper was picked by the run, not the curator."
    return Finding(
        id=finding_id,
        source_id=source.id,
        statement=statement,
        locator=DECLARED_LOCATOR,
        support="supports",
        rsid=effect.rsid,
        allele=allele,
    )


def picked_source(source: Source) -> Source:
    """The source of a paper the run linked to the effect by its title: its
    note says so (the title stays first)."""
    return source.model_copy(update={"notes": f"{source.notes} {PICKED_NOTE}"})


def results_line(results: Results) -> str:
    """ "no copies: Slow, one copy: Slow, two copies: Fast"."""
    return ", ".join(
        f"{key.replace('_', ' ')}: {result.label}"
        for key, result in results.by_key().items()
    )


def why_educational(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
) -> list[str]:
    """Why the entry is educational, for the run record; empty for a
    decision table."""
    effect = seed.effect
    if effect is None:
        return [
            "educational: the seed declares no effect; tick an effect suggestion "
            "(or fill in the effect block) and enter a result for each genotype"
        ]
    if effect.rsid not in resolved:
        return [f"educational: the declared marker {effect.rsid} was not resolved"]
    pair = alleles[effect.rsid]
    if on_pair(effect.allele, pair) is None:
        return [
            f"educational: the declared allele {effect.allele} is not on the "
            f"studied pair {'/'.join(pair)} of {effect.rsid}"
        ]
    return []


def draft_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    *,
    provenance: Provenance,
    rated: Rating | None = None,
) -> TraitEntry:
    plan = plan_entry(seed, resolved, alleles, findings)
    content = draft_content(
        seed, resolved, alleles, sources, findings, plan, rated=rated
    )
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
    *,
    rated: Rating | None = None,
) -> DraftContent:
    """``rated`` is the evidence level and its note from ``evidence`` with
    the run's papers; without it the level comes from the findings alone."""
    trait = _trait_phrase(seed)
    decides = plan.strategy == "decision_table"
    by_source = {source.id: source for source in sources}
    by_rsid = {
        rsid: [finding.id for finding in findings if finding.rsid == rsid]
        for rsid in resolved
    }
    ordered = public_findings(findings, resolved)
    # The template's paragraphs quote what papers report, never the curator's
    # declaration (it is cited by the results, not shown as a sentence).
    shown = [f for f in ordered if f.locator != DECLARED_LOCATOR] or [
        f for f in findings if f.rsid in resolved and f.locator != DECLARED_LOCATOR
    ][:1]
    primary = resolved[plan.primary]
    allele = plan.effect[plan.primary]
    supporting = [f.id for f in plan.support[plan.primary]] or [ordered[0].id]
    pair = "/".join(alleles[plan.primary])

    # The simple and genetic layers say the result in plain words; study
    # details (p-values, study names) stay in the technical and research ones.
    if decides:
        simple = [
            DraftSection(
                title="What your result says",
                body=_plain_result(seed, primary, plan, alleles),
                finding_ids=supporting,
            )
        ]
    else:
        simple = _sections(
            "What the research reports",
            f"For {trait}, the research reports the following.",
            [(_reported(finding), [finding.id]) for finding in shown],
            [
                "This entry explains those findings; it does not predict how "
                "strongly anyone is affected.",
                "It is educational, not medical advice.",
            ],
        )
    genetic = _sections(
        "The markers",
        READING_SENTENCE[plan.inheritance].format(allele=allele) if decides else "",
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
        [(_evidence_sentence(finding, by_source), [finding.id]) for finding in shown],
        [
            "Each statement names the study and the part of it where it is reported.",
            "Nothing beyond these statements is claimed here.",
            "The texts are educational, not medical advice.",
        ],
    )
    spotlight = _sections(
        "The sources",
        "",
        _source_sentences(shown, by_source),
        [
            "Each source links to the place where it was published.",
            "No source beyond the research is used.",
        ],
    )
    if decides:
        practical = (
            f"This result reads one marker. Other genes and everyday factors also "
            f"shape {trait}, so what you notice yourself is a better guide than "
            "the genotype alone. Nothing here is medical advice."
        )
    else:
        practical = (
            f"The studies do not support a personal outcome for {trait} "
            "from any single genotype, so this entry only explains the markers. "
            "Nothing here is medical advice; your own experience and a clinician's "
            "view matter more than a genotype."
        )

    others = len(resolved) - 1
    further = f" plus {_few(others)} further marker{'s' if others > 1 else ''}"
    reads = (
        f"This trait reads {plan.primary} {_gene(primary)} (alleles {pair})"
        f"{further if others else ''}"
    )
    if decides:
        technical_summary = (
            f"{reads}; the research reports its {allele} allele for {trait}. "
            "Other genes are not modelled."
        )
        simple_summary = (
            f"Your result depends on how many copies of the {allele} allele you "
            f"carry at {plan.primary}."
        )
        model_limit = (
            f"This result is based on one marker, {plan.primary} {_gene(primary)}. "
            f"It counts copies of the {allele} allele reported in the included "
            "research and does not model other genes, non-genetic factors, "
            "severity or risk."
        )
        outcomes = _outcomes(seed, plan, supporting)
    else:
        technical_summary = (
            f"{reads}; no study the entry includes supports an allele of it for "
            f"{trait}, so nothing is derived."
        )
        simple_summary = (
            "No personal outcome is derived; the markers are explained from the "
            "included research."
        )
        model_limit = (
            f"This entry explains {_few(len(resolved))} marker"
            f"{'s' if len(resolved) > 1 else ''} from the research and "
            "derives no personal outcome; it does not model other genes, "
            "non-genetic factors, severity or risk."
        )
        outcomes = [_educational_outcome(seed, [f.id for f in ordered])]
    level, rationale = rated or evidence(seed, plan, resolved, findings, sources)
    genes = list(dict.fromkeys(m.gene for m in resolved.values() if m.gene))
    marker_word = "markers show" if len(resolved) > 1 else "marker shows"
    return DraftContent(
        description=(
            f"How {trait} differs between people, and what its "
            f"{' and '.join(genes) + ' ' if genes else ''}{marker_word}."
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
        genotype_meanings=build_meanings(seed, resolved, alleles, plan, outcomes),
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


def _plain_result(
    seed: Seed, marker: ResolvedMarker, plan: Plan, alleles: dict[str, list[Allele]]
) -> str:
    """ "Eye Color is linked to one marker, rs12913832, in the HERC2 gene.
    Everyone has two copies of this marker, one from each parent, and each
    copy carries the letter A or G. With two copies of G the result is "Blue
    eyes"; with one copy or none it is "Darker eyes"." """
    first, second = alleles[plan.primary]
    allele = plan.effect[plan.primary]
    label = {copies: f'"{plan.result(copies).label}"' for copies in (0, 1, 2)}
    if label[1] == label[2]:
        results = f"With one or two copies of {allele} the result is {label[2]}; "
        results += f"with none it is {label[0]}."
    elif label[1] == label[0]:
        results = f"With two copies of {allele} the result is {label[2]}; "
        results += f"with one copy or none it is {label[0]}."
    else:
        results = (
            f"With two copies of {allele} the result is {label[2]}, with one copy "
            f"{label[1]} and with none {label[0]}."
        )
    gene = f"in the {marker.gene} gene" if marker.gene else "between genes"
    return (
        f"{seed.name} is linked to one marker, {plan.primary}, {gene}. Everyone "
        "has two copies of this marker, one from each parent, and each copy "
        f"carries the letter {first} or {second}. {results}"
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


def _sections(
    title: str,
    lead: str,
    items: list[tuple[str, list[str]]],
    extras: list[str],
) -> list[DraftSection]:
    """One section: the lead, the first ``MAX_SECTION_ITEMS`` sentences (each
    tied to finding ids) and the closing sentences. What does not fit is left
    to the evidence list and the curator, never continued into "(continued)"
    sections."""
    chosen = items[:MAX_SECTION_ITEMS]
    ids: list[str] = []
    for _, finding_ids in chosen:
        ids.extend(i for i in finding_ids if i not in ids)
    body = " ".join([lead, *(sentence for sentence, _ in chosen), *extras]).strip()
    return [DraftSection(title=title, body=body, finding_ids=ids)]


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
        f"{head} it is explained from the research, and no outcome is "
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
    if plan.strategy == "decision_table" and rsid == plan.primary:
        return (
            f"{head} the research reports its {plan.effect[rsid]} allele "
            f"for {trait}."
        )
    return f"{head} it is shown for context, and no outcome is derived from it."


def build_meanings(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    plan: Plan,
    outcomes: list[DraftOutcome],
) -> list[DraftMeaning]:
    """Every marker's genotype meanings. The deciding marker's are built from
    the results and the final ``outcomes``' headlines ("Two copies of the A
    allele: You probably break down caffeine quickly.", effect "Fast"); a
    context marker's and an educational entry's are boilerplate."""
    headlines = {outcome.key: outcome.headline for outcome in outcomes}
    found: list[DraftMeaning] = []
    for rsid in resolved:
        allele = plan.effect[rsid]
        decides = plan.strategy == "decision_table" and rsid == plan.primary
        for genotype in plan.genotypes(rsid, alleles):
            copies = genotype.count(allele)
            count = COPIES[copies].capitalize()
            if decides:
                result = plan.result(copies)
                key = OUTCOME_KEYS[copies]
                said = headlines.get(key) or built_headline(result.label)
                if said == built_headline(result.label):
                    said = result.label
                if not said.endswith((".", "!", "?")):
                    said += "."
                meaning = f"{count} of the {allele} allele: {said}"
                effect = result.label
            else:
                meaning = (
                    f"{count} of the {allele} allele of {rsid}; this marker is "
                    "shown for context only."
                )
                effect = (
                    "Context only; no outcome derived"
                    if plan.strategy == "decision_table"
                    else "Explained only; no outcome derived"
                )
            found.append(
                DraftMeaning(
                    rsid=rsid,
                    genotype=genotype,
                    meaning=meaning,
                    effect=effect,
                    outcome=OUTCOME_KEYS[copies] if decides else None,
                )
            )
    return found


def built_headline(label: str) -> str:
    """The headline when neither the curator nor the model wrote one."""
    return f"Your result: {label}."


def card_tooltip(plan: Plan, copies: int) -> str:
    """ "Your rs762551 genotype has two copies of the A allele. Educational,
    not medical advice." """
    allele = plan.effect[plan.primary]
    return (
        f"Your {plan.primary} genotype has {COPIES[copies]} of the {allele} "
        f"allele. {NOT_ADVICE}"
    )


def _outcomes(seed: Seed, plan: Plan, finding_ids: list[str]) -> list[DraftOutcome]:
    """Three outcomes keyed by copies of the counted allele: the curator's
    result as the label, their headline if given, and plain texts built from
    the result (the last resort when a model text is dropped). No digits."""
    trait = _trait_phrase(seed)
    rsid, allele = plan.primary, plan.effect[plan.primary]
    one_copy: dict[Inheritance, str] = {
        "dominant": "one copy reads like two copies",
        "recessive": "one copy reads like no copies",
        "unclear": "one copy reads differently from both no copies and two copies",
    }
    outcomes: list[DraftOutcome] = []
    for copies in (0, 1, 2):
        result = plan.result(copies)
        label = result.label
        count = COPIES[copies]
        has = f"Your {rsid} genotype has {count} of the {allele} allele"
        if copies == 1:
            tooltip = f'{has}, and {one_copy[plan.inheritance]}: "{label}".'
        else:
            tooltip = f'{has}, which the research links to "{label}".'
        outcomes.append(
            DraftOutcome(
                key=OUTCOME_KEYS[copies],
                tone=plan.tone(copies),
                label=label,
                headline=result.headline or built_headline(label),
                headline_tooltip=tooltip,
                card_tooltip=card_tooltip(plan, copies),
                outcome_summary=f'For {trait}, your result is "{label}".',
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
        headline="This trait is explained, not predicted, from the research.",
        headline_tooltip=(
            f"For {trait}, this entry explains the markers and the included "
            "research without deriving a personal result from any single "
            "genotype."
        ),
        card_tooltip=(
            f"For {trait}, the markers are explained from the research, "
            "but no personal outcome is derived from a genotype."
        ),
        outcome_summary=(
            "This entry describes what the studies report about the "
            f"markers of {trait} without turning any genotype into a personal "
            "result."
        ),
        finding_ids=finding_ids,
    )


def evidence(
    seed: Seed,
    plan: Plan,
    resolved: dict[str, ResolvedMarker],
    findings: list[Finding],
    sources: list[Source],
    papers: list[Document] | None = None,
    gwas_failed: bool = False,
) -> Rating:
    """The evidence level from two simple signals, with a note that says
    which rule applied:

    - strong: the GWAS Catalog lists a genome-wide association of the deciding
      marker with the trait (a supporting GWAS finding of that marker);
    - moderate: no such row, but two or more ``papers`` name the marker or its
      gene and a trait word in their title or abstract;
    - limited: anything less.

    When the GWAS lookup failed, the papers decide (at most moderate) and the
    note says so."""
    rsid, trait = plan.primary, _trait_phrase(seed)
    by_source = {source.id: source for source in sources}
    hits = [
        finding
        for finding in findings
        if finding.rsid == rsid
        and finding.support == "supports"
        and finding.locator.startswith(GWAS_LOCATOR)
    ]
    if hits:
        first = hits[0]
        study = by_source[first.source_id].name if first.source_id in by_source else ""
        more = f", and {_few(len(hits) - 1)} more" if len(hits) > 1 else ""
        return (
            "strong",
            f"Strong: the GWAS Catalog lists a genome-wide association of {rsid} "
            f"with {first.phenotype or trait} ({study}){more}.",
        )
    words = trait_words(seed)
    about = [
        document
        for document in papers or []
        if names_marker(f"{document.title} {document.abstract}", rsid, resolved)
        and names_trait_word(f"{document.title} {document.abstract}", words)
    ]
    failed = (
        " The GWAS Catalog lookup failed, so the level rests on the papers alone."
        if gwas_failed
        else ""
    )
    # All of them count; only those the entry cites (its sources) are named.
    cited = {finding.source_id for finding in findings}
    named = [
        citation_name(document) for document in about if source_id_of(document) in cited
    ][:3]
    among = f", among them {', '.join(named)}" if named else ""
    if len(about) >= 2:
        return (
            "moderate",
            f"Moderate: no genome-wide GWAS association of {rsid} with {trait} is "
            f"listed, but {len(about)} papers name the marker or its gene and the "
            f"trait{among}.{failed}",
        )
    return (
        "limited",
        f"Limited: no genome-wide GWAS association of {rsid} with {trait} is "
        f"listed, and fewer than two papers name the marker or its gene and the "
        f"trait{among}.{failed}",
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
            f"The studies report their populations as: "
            f"{'; '.join(populations)}. The findings may not generalize to everyone."
        )
    else:
        population = (
            "The findings do not state the populations studied, so how "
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
        f"counts copies of the {allele} allele reported in the research.",
        population,
        f"Carrying the {allele} allele does not guarantee {trait}, and not carrying "
        "it does not exclude it.",
        FORWARD_STRAND,
    ]
