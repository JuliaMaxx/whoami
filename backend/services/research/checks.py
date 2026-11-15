"""Automatic checks on a draft: the rules the schema cannot express.

Errors are facts a curator must fix before approval; warnings are style."""

import re
from collections.abc import Iterable

from backend.models.trait import EDUCATIONAL, UNAVAILABLE, DecisionTable, TraitEntry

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
INCLUDED_WORDING = re.compile(r"\bincluded (?:research|stud(?:y|ies))\b", re.IGNORECASE)
# Quantities in words. "no", "one" and "two" stay allowed: they count allele
# copies, which is how outcome texts must say it.
NUMBER_WORDS = re.compile(
    r"%|\b(?:percent(?:age)?s?|per cent|probabilit(?:y|ies)|odds(?: ratios?)?"
    r"|risk scores?|chances?|hazard ratios?|relative risks?|fold"
    r"|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen"
    r"|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty"
    r"|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?"
    r"|half|halves|quarters?|third|thirds|dozens?|twice|thrice|zero)\b",
    re.IGNORECASE,
)
COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}
PALINDROMIC = ({"A", "T"}, {"C", "G"})


def word_count(text: str) -> int:
    return len(text.split())


def strip_identifiers(text: str) -> str:
    """Gene symbols (ALDH2, CYP1A2), rsIDs and build names carry digits that are
    names, not numbers."""
    return IDENTIFIER.sub("", text)


def normalize_text(text: str) -> str:
    return " ".join(text.split()).casefold()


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
    _check_outcomes(entry, results)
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
            if re.search(r"\d", strip_identifiers(text)):
                results.append(
                    _error(
                        "number_in_outcome",
                        f"outcome {key}.{field}: no numbers in outcome texts; spell "
                        "out allele copy counts",
                    )
                )
            words = sorted(
                {
                    m.group(0).lower()
                    for m in NUMBER_WORDS.finditer(strip_identifiers(text))
                }
            )
            if words:
                results.append(
                    _error(
                        "quantity_in_outcome",
                        f"outcome {key}.{field}: no quantities or probabilities in "
                        f"outcome texts (found {', '.join(words)})",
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
