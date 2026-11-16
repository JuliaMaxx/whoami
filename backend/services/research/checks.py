"""Automatic checks on a draft: the rules the schema cannot express.

Errors are facts a curator must fix before approval; warnings are style."""

import re
from collections.abc import Iterable

from backend.models.trait import (
    EDUCATIONAL,
    UNAVAILABLE,
    DecisionTable,
    Finding,
    TraitEntry,
)

from .phenotype import is_negative
from .types import CheckResult, Document, ResolvedMarker

# Word counts measured on the original hand-written content.
LENGTH_TARGETS: dict[str, tuple[int, int]] = {
    "description": (11, 18),
    "simple_summary": (11, 15),
    "technical_summary": (22, 24),
    "section": (33, 53),
    "headline": (8, 11),
    "tooltip": (17, 33),
    "outcome_summary": (17, 26),
}
IDENTIFIER = re.compile(r"\b(?:rs\d+|GRCh3[78]|[A-Z][A-Z0-9]*\d[A-Z0-9]*)\b")
# Straight, curly, single and double quotation marks and primes compare equal.
QUOTE_MARKS = str.maketrans({mark: '"' for mark in "'`‘’‚‛“”„‟′″"})
INCLUDED_WORDING = re.compile(r"\bincluded (?:research|stud(?:y|ies))\b", re.IGNORECASE)
# Quantities in words. "no", "one" and "two" stay allowed: they count allele
# copies, which is how outcome texts must say it.
NUMBER_WORDS = re.compile(
    r"%|\b(?:percent(?:age)?s?|per cent|probabilit(?:y|ies)|odds(?: ratios?)?"
    r"|risk scores?|chances?|hazard ratios?|relative risks?|fold"
    r"|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen"
    r"|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty"
    r"|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?"
    r"|half|halves|quarters?|third|thirds|dozens?|twice|thrice|zero"
    r"|(?:two|three|four|five|six|seven|eight|nine|ten|twenty|hundred|thousand"
    r"|many|several)-?fold)\b",
    re.IGNORECASE,
)
# A number written with digits ("70", "7.5", "1,000"), not the digit of a name
# such as "f1" (finding ids) once identifiers are stripped.
NUMBER = re.compile(r"(?<![A-Za-z\d.,])\d+(?:[.,]\d+)*")
COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}
PALINDROMIC = ({"A", "T"}, {"C", "G"})


def word_count(text: str) -> int:
    return len(text.split())


def strip_identifiers(text: str) -> str:
    """Gene symbols (ALDH2, CYP1A2), rsIDs and build names carry digits that are
    names, not numbers."""
    return IDENTIFIER.sub("", text)


def normalize_text(text: str) -> str:
    """Whitespace collapsed, case folded and every quotation mark made one: a
    model that writes 'rapid' for "rapid" (or a curly quote for a straight one)
    still quotes the text verbatim."""
    return " ".join(text.translate(QUOTE_MARKS).split()).casefold()


def has_errors(results: Iterable[CheckResult]) -> bool:
    return any(result.level == "error" for result in results)


def _error(name: str, message: str) -> CheckResult:
    return CheckResult(name=name, level="error", message=message)


def _warning(name: str, message: str) -> CheckResult:
    return CheckResult(name=name, level="warning", message=message)


def _length(target: str, slot: str, text: str, results: list[CheckResult]) -> None:
    low, high = LENGTH_TARGETS[target]
    count = word_count(text)
    if not low <= count <= high:
        results.append(
            _warning("length_target", f"{slot}: {count} words, target {low}-{high}")
        )


def check_entry(
    entry: TraitEntry,
    resolved: dict[str, ResolvedMarker],
    documents: Iterable[Document] = (),
) -> list[CheckResult]:
    results: list[CheckResult] = []
    _check_markers(entry, resolved, results)
    _check_citations(entry, results)
    _check_direction(entry, resolved, results)
    _check_outcomes(entry, results)
    _check_texts(entry, results)
    _check_section_numbers(entry, results)
    _check_lengths(entry, results)
    _check_quotes(entry, list(documents), results)
    _check_sources(entry, results)
    return results


def _check_markers(
    entry: TraitEntry, resolved: dict[str, ResolvedMarker], results: list[CheckResult]
) -> None:
    for marker in entry.markers:
        reference = resolved.get(marker.rsid)
        if reference is None:
            results.append(
                _error("marker_unresolved", f"{marker.rsid}: not resolved in RefSNP")
            )
            continue
        pair = "/".join(marker.alleles)
        if not set(marker.alleles) <= set(reference.alleles):
            results.append(
                _error(
                    "allele_orientation",
                    f"{marker.rsid}: alleles {pair} are not among the RefSNP "
                    f"alleles {'/'.join(reference.alleles)}",
                )
            )
            flipped = {COMPLEMENT.get(allele, allele) for allele in marker.alleles}
            if flipped <= set(reference.alleles):
                results.append(
                    _warning(
                        "allele_reverse_strand",
                        f"{marker.rsid}: {pair} is the complement of alleles at "
                        "this site; the pair looks like a reverse-strand report",
                    )
                )
        if reference.reference_allele not in marker.alleles:
            results.append(
                _error(
                    "reference_not_studied",
                    f"{marker.rsid}: the reference allele "
                    f"{reference.reference_allele} is not in the studied pair {pair}",
                )
            )
        if set(marker.alleles) in PALINDROMIC:
            results.append(
                _warning(
                    "palindromic_site",
                    f"{marker.rsid}: {pair} is an A/T or C/G site; the strand cannot "
                    "be told from the alleles, so check the orientation by hand",
                )
            )
        for placement in reference.placements:
            own = marker.placement(placement.genome_build)
            if own is None or own != placement:
                results.append(
                    _error(
                        "placement_mismatch",
                        f"{marker.rsid}: {placement.genome_build} placement differs "
                        "from RefSNP",
                    )
                )


def _check_citations(entry: TraitEntry, results: list[CheckResult]) -> None:
    for slot, section in entry.sections():
        if not section.finding_ids:
            results.append(
                _error("uncited_section", f"{slot} ({section.title!r}) cites nothing")
            )
    for key, outcome in entry.interpretation.outcomes.items():
        if key not in (UNAVAILABLE, EDUCATIONAL) and not outcome.finding_ids:
            results.append(_error("uncited_outcome", f"outcome {key} cites nothing"))
    if isinstance(entry.interpretation, DecisionTable):
        primary = entry.interpretation.primary_marker
        supported = any(
            finding.support == "supports"
            and finding.rsid == primary
            and finding.allele is not None
            for finding in entry.evidence.findings
        )
        if not supported:
            results.append(
                _error(
                    "primary_without_support",
                    f"no supporting finding names {primary} with an allele; the "
                    "decision table rests on nothing",
                )
            )
    cited = {finding_id for _, ids in entry.citations() for finding_id in ids}
    for finding in entry.evidence.findings:
        if finding.id not in cited:
            results.append(
                _warning("unused_finding", f"finding {finding.id} is never cited")
            )


def _check_outcomes(entry: TraitEntry, results: list[CheckResult]) -> None:
    for key, outcome in entry.interpretation.outcomes.items():
        if key == UNAVAILABLE:
            continue
        wording = " ".join(
            [outcome.headline_tooltip, outcome.card_tooltip, outcome.outcome_summary]
        )
        if not INCLUDED_WORDING.search(wording):
            results.append(
                _error(
                    "outcome_wording",
                    f"outcome {key}: say 'in the included research' or "
                    "'in the included studies'",
                )
            )
        fields = {
            "headline": outcome.headline,
            "headline_tooltip": outcome.headline_tooltip,
            "card_tooltip": outcome.card_tooltip,
            "outcome_summary": outcome.outcome_summary,
        }
        for field, text in fields.items():
            _check_quantities(f"outcome {key}.{field}", text, "outcome", results)


def _check_quantities(
    slot: str, text: str, kind: str, results: list[CheckResult]
) -> None:
    """No digits and no quantity words; gene symbols and rsIDs are names."""
    where = "outcome texts" if kind == "outcome" else "summaries or genotype meanings"
    plain = strip_identifiers(text)
    if re.search(r"\d", plain):
        results.append(
            _error(
                f"number_in_{kind}",
                f"{slot}: no numbers in {where}; spell out allele copy counts",
            )
        )
    words = sorted({m.group(0).lower() for m in NUMBER_WORDS.finditer(plain)})
    if words:
        results.append(
            _error(
                f"quantity_in_{kind}",
                f"{slot}: no quantities or probabilities in {where} "
                f"(found {', '.join(words)})",
            )
        )


def quantity_problem(text: str) -> str | None:
    """Why a text breaks the no-quantity rule of outcomes, summaries and
    genotype meanings, or None. The model drafter's repair step uses it."""
    plain = strip_identifiers(text)
    if re.search(r"\d", plain):
        return "it has a number"
    words = sorted({m.group(0).lower() for m in NUMBER_WORDS.finditer(plain)})
    if words:
        return f"it has quantity words ({', '.join(words)})"
    return None


def _check_texts(entry: TraitEntry, results: list[CheckResult]) -> None:
    """The summaries and the genotype meanings are read next to the result, so
    they follow the outcome rule: no numbers, no quantities."""
    texts = entry.texts
    slots = {
        "texts.simple_summary": texts.simple_summary,
        "texts.technical_summary": texts.technical_summary,
        "texts.model_limit_summary": texts.model_limit_summary,
    }
    for marker in entry.markers:
        for meaning in marker.genotype_meanings:
            where = f"marker {marker.rsid} {meaning.genotype}"
            slots[f"{where}.meaning"] = meaning.meaning
            slots[f"{where}.effect"] = meaning.effect
    for slot, text in slots.items():
        _check_quantities(slot, text, "text", results)


def _check_section_numbers(entry: TraitEntry, results: list[CheckResult]) -> None:
    """A number in a section body must come from a finding the section cites
    (its statement, quote, population or locator, or its source's citation)."""
    findings = {finding.id: finding for finding in entry.evidence.findings}
    sources = {source.id: source for source in entry.evidence.sources}
    for slot, section in entry.sections():
        backing: list[str] = []
        for finding_id in section.finding_ids:
            finding = findings.get(finding_id)
            if finding is None:
                continue
            backing += [
                finding.statement,
                finding.quote or "",
                finding.population or "",
                finding.locator,
            ]
            source = sources.get(finding.source_id)
            if source is not None:
                backing += [source.name, source.reference]
                backing += [source.pmid or "", source.doi or ""]
        cited = " ".join(backing)
        unsupported = sorted(
            {
                number
                for number in NUMBER.findall(strip_identifiers(section.body))
                if not re.search(
                    rf"(?<![\d.,]){re.escape(number)}(?![\d]|[.,]\d)", cited
                )
            }
        )
        if unsupported:
            results.append(
                _warning(
                    "unsupported_number",
                    f"{slot} ({section.title!r}): {', '.join(unsupported)} is not in "
                    "any finding it cites; a number may appear only when a cited "
                    "finding states it",
                )
            )


def _on_pair(letter: str, pair: list[str]) -> str | None:
    """The letter on the forward strand of the studied pair, if it is one."""
    if letter in pair:
        return letter
    flipped = COMPLEMENT.get(letter)
    return flipped if flipped in pair else None


def _trait_allele(finding: Finding, pair: list[str], negative: bool) -> str | None:
    """The allele of the pair a supporting finding names, on the forward strand;
    None when its phenotype has the other polarity than the trait ("lactose
    intolerance" for "lactose digestion ability", "enzyme deficiency" for
    "alcohol flush reaction"): its allele may well be the other one."""
    if finding.phenotype and is_negative(finding.phenotype) != negative:
        return None
    return _on_pair(str(finding.allele), pair)


def _check_direction(
    entry: TraitEntry, resolved: dict[str, ResolvedMarker], results: list[CheckResult]
) -> None:
    """The allele whose copies the table counts: every supporting finding of the
    primary marker must point to that one allele, it must not rest on
    model-extracted findings alone, and the reference allele gets a second look.

    Every "supports" finding of the trait's polarity counts, whatever its
    phenotype: "supports" means the finding goes with the trait, so one about
    another phenotype ("alcohol consumption" for "alcohol flush reaction") that
    names the other allele is mislabeled and the curator should make it
    context."""
    if not isinstance(entry.interpretation, DecisionTable):
        return
    primary = entry.primary_marker
    if primary is None:
        return
    negative = is_negative(entry.name)
    by_allele: dict[str, list[Finding]] = {}
    for finding in entry.evidence.findings:
        if (
            finding.support != "supports"
            or finding.rsid != primary.rsid
            or finding.allele is None
        ):
            continue
        letter = _trait_allele(finding, list(primary.alleles), negative)
        if letter is not None:
            by_allele.setdefault(letter, []).append(finding)
    if len(by_allele) > 1:
        named = "; ".join(
            f"{letter} ({', '.join(f.id for f in items)})"
            for letter, items in sorted(by_allele.items())
        )
        results.append(
            _error(
                "effect_allele_conflict",
                f"{primary.rsid}: supporting findings point to different alleles "
                f"for the trait after strand normalization: {named}; make the "
                "findings that are not about the trait context",
            )
        )
    counted = next(
        (
            rule.genotype[0]
            for rule in entry.interpretation.rules
            if rule.outcome == "two_copies"
        ),
        None,
    )
    if counted is None:
        return
    backing = by_allele.get(counted, [])
    if backing and all(finding.quote is not None for finding in backing):
        results.append(
            _warning(
                "direction_from_model",
                f"{primary.rsid}: the counted allele {counted} is named only by "
                f"model-extracted findings ({', '.join(f.id for f in backing)}); "
                "verify the quotes before approval",
            )
        )
    reference = resolved.get(primary.rsid)
    if reference is not None and counted == reference.reference_allele:
        results.append(
            _warning(
                "counted_reference_allele",
                f"{primary.rsid}: the counted allele {counted} is the reference "
                "allele; check that the source reports it as the effect allele",
            )
        )


def _check_lengths(entry: TraitEntry, results: list[CheckResult]) -> None:
    texts = entry.texts
    _length("description", "texts.description", texts.description, results)
    _length("simple_summary", "texts.simple_summary", texts.simple_summary, results)
    _length(
        "technical_summary", "texts.technical_summary", texts.technical_summary, results
    )
    for slot, section in entry.sections():
        _length("section", slot, section.body, results)
    for key, outcome in entry.interpretation.outcomes.items():
        _length("headline", f"outcome {key}.headline", outcome.headline, results)
        _length(
            "tooltip",
            f"outcome {key}.headline_tooltip",
            outcome.headline_tooltip,
            results,
        )
        _length("tooltip", f"outcome {key}.card_tooltip", outcome.card_tooltip, results)
        _length(
            "outcome_summary",
            f"outcome {key}.outcome_summary",
            outcome.outcome_summary,
            results,
        )


def _check_quotes(
    entry: TraitEntry, documents: list[Document], results: list[CheckResult]
) -> None:
    """A quoted passage must appear verbatim in the paper it is attributed to."""
    by_pmid = {doc.pmid: doc for doc in documents if doc.pmid}
    sources = {source.id: source for source in entry.evidence.sources}
    for finding in entry.evidence.findings:
        if finding.quote is None:
            continue
        source = sources[finding.source_id]
        document = by_pmid.get(source.pmid or "")
        if document is None:
            continue  # nothing fetched to compare with; the locator still names it
        haystack = normalize_text(document.abstract + " " + (document.full_text or ""))
        if normalize_text(finding.quote) not in haystack:
            results.append(
                _error(
                    "quote_not_verbatim",
                    f"finding {finding.id}: the quote is not in the fetched text of "
                    f"{source.id}",
                )
            )


def _check_sources(entry: TraitEntry, results: list[CheckResult]) -> None:
    for source in entry.evidence.sources:
        if not source.pmid and not source.doi:
            results.append(
                _warning(
                    "source_unidentified", f"source {source.id} has no PMID or DOI"
                )
            )
