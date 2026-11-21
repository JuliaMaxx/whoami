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
    linked_paths,
)

from .phenotype import direction_words, is_negative, phrase_words
from .types import CheckResult, Document, Effect, ResolvedMarker

# Names with digits: rsIDs, builds, gene symbols ("CYP1A2"), star alleles
# ("*1F", "ALDH2*2") and enzyme subfamilies ("P450 1A2").
IDENTIFIER = re.compile(
    r"\b(?:rs\d+|GRCh3[78]|[A-Z][A-Z0-9]*\d[A-Z0-9]*)\b|\*\d+[A-Z]?\b|\b\d+[A-Z]\d+\b"
)
# Straight, curly, single and double quotation marks and primes compare equal.
QUOTE_MARKS = str.maketrans({mark: '"' for mark in "'`‘’‚‛“”„‟′″"})
# Quantities in words. "no", "one" and "two" stay allowed: they count allele
# copies, which is how outcome texts must say it.
NUMBER_WORDS = re.compile(
    r"%|\b(?:percent(?:age)?s?|per cent|odds(?: ratios?)?"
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
DECLARED_LOCATOR = "Curator declaration"  # the curator's effect as a finding
SCAN_LOCATOR = " (sentence scan)"  # the end of a sentence-scan locator
PICKED_NOTE = (
    "Linked automatically by its title and abstract; the result follows the "
    "curator's reading of the research."
)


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


def check_entry(
    entry: TraitEntry,
    resolved: dict[str, ResolvedMarker],
    documents: Iterable[Document] = (),
    *,
    effect: Effect | None = None,
) -> list[CheckResult]:
    """``effect`` is the curator's declaration the entry was drafted from (the
    run's seed); without it the effect checks are skipped."""
    results: list[CheckResult] = []
    _check_markers(entry, resolved, results)
    _check_citations(entry, results)
    if effect is not None:
        _check_effect(entry, resolved, effect, results)
    _check_outcomes(entry, results)
    _check_texts(entry, results)
    _check_educational(entry, results)
    _check_section_numbers(entry, results)
    # No word-count targets: the friendly texts are as long as they need to
    # be, and the drafter cuts a model text at its length in characters.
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
    """A pipeline draft must ground every section and result in findings. A
    manual entry is linked field by field instead, and an unlinked field is
    only a warning: it never blocks approval."""
    if entry.provenance.method == "manual":
        _, unlinked = linked_paths(entry)
        for path in unlinked:
            results.append(
                _warning("unlinked_field", f"{path} is not linked to a source")
            )
    else:
        for slot, section in entry.sections():
            if not section.finding_ids:
                results.append(
                    _error(
                        "uncited_section", f"{slot} ({section.title!r}) cites nothing"
                    )
                )
        for key, outcome in entry.interpretation.outcomes.items():
            if key not in (UNAVAILABLE, EDUCATIONAL) and not outcome.finding_ids:
                results.append(
                    _error("uncited_outcome", f"outcome {key} cites nothing")
                )
    cited = {finding_id for _, ids in entry.finding_citations() for finding_id in ids}
    cited |= {item for ids in entry.citations.values() for item in ids}
    for finding in entry.evidence.findings:
        # Context findings (titles, snippets, other traits) are background.
        if finding.support == "supports" and finding.id not in cited:
            results.append(
                _warning("unused_finding", f"finding {finding.id} is never cited")
            )


def _check_outcomes(entry: TraitEntry, results: list[CheckResult]) -> None:
    for key, outcome in entry.interpretation.outcomes.items():
        if key == UNAVAILABLE:
            continue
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
                f"{slot}: no quantities in {where} (found {', '.join(words)})",
            )
        )


def quantity_problem(text: str) -> str | None:
    """Why a text breaks the no-quantity rule of outcomes, summaries and
    genotype meanings, or None. The model drafter's sentence checks use it."""
    plain = strip_identifiers(text)
    if re.search(r"\d", plain):
        return "it has a number"
    words = sorted({m.group(0).lower() for m in NUMBER_WORDS.finditer(plain)})
    if words:
        return f"it has quantity words ({', '.join(words)})"
    return None


def direction_problem(text: str, allowed: Iterable[str] = ()) -> str | None:
    """Why a text gives a genotype a direction ("Faster caffeine metabolism"),
    or None. Words of the trait's own name ("High ...") are allowed. An
    educational entry derives no outcome, so its marker texts must not."""
    words = direction_words(text) - set(phrase_words(" ".join(allowed)))
    if words:
        return f"it gives a direction ({', '.join(sorted(words))})"
    return None


def _check_educational(entry: TraitEntry, results: list[CheckResult]) -> None:
    """An entry without a decision table says nothing about which genotype goes
    with more or less of the trait: no direction words in its marker summaries,
    genotype meanings or effects."""
    if isinstance(entry.interpretation, DecisionTable):
        return
    for marker in entry.markers:
        slots = {f"marker {marker.rsid}.summary": marker.summary}
        for meaning in marker.genotype_meanings:
            where = f"marker {marker.rsid} {meaning.genotype}"
            slots[f"{where}.meaning"] = meaning.meaning
            slots[f"{where}.effect"] = meaning.effect
        for slot, text in slots.items():
            problem = direction_problem(text, [entry.name])
            if problem:
                results.append(
                    _error(
                        "direction_in_educational",
                        f"{slot}: {problem}, but no included finding sets one; "
                        "describe the copies only",
                    )
                )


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
        unsupported = unsupported_numbers(section.body, " ".join(backing))
        if unsupported:
            results.append(
                _warning(
                    "unsupported_number",
                    f"{slot} ({section.title!r}): {', '.join(unsupported)} is not in "
                    "any finding it cites; a number may appear only when a cited "
                    "finding states it",
                )
            )


def unsupported_numbers(text: str, backing: str) -> list[str]:
    """The numbers of a text (gene symbols and rsIDs aside) that ``backing``
    does not state; "7" is not backed by "7.5" or "17"."""
    return sorted(
        {
            number
            for number in NUMBER.findall(strip_identifiers(text))
            if not re.search(rf"(?<![\d.,]){re.escape(number)}(?![\d]|[.,]\d)", backing)
        }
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


def _check_effect(
    entry: TraitEntry,
    resolved: dict[str, ResolvedMarker],
    effect: Effect,
    results: list[CheckResult],
) -> None:
    """The declaration is source-grounded and readable at the site; a
    supporting finding that names the other allele is worth a read.

    - error: the declared PMID is not among the entry's sources;
    - error: the declared marker was not resolved, or its allele (nor the
      complement) is not at the site, so nothing can be counted;
    - warning: a supporting finding of the declared marker, of the trait's
      polarity, names the other allele of the studied pair."""
    if effect.pmid is None:
        _check_picked_paper(entry, effect, results)
    elif all(source.pmid != effect.pmid for source in entry.evidence.sources):
        results.append(
            _error(
                "effect_source_missing",
                f"the declared effect cites PMID {effect.pmid}, which is not among "
                "the entry's sources (the paper was not fetched); the decision "
                "must rest on a paper the entry cites",
            )
        )
    reference = resolved.get(effect.rsid)
    if reference is None:
        results.append(
            _error(
                "effect_marker_unresolved",
                f"the declared marker {effect.rsid} was not resolved in RefSNP",
            )
        )
        return
    letter = effect.allele
    if letter not in reference.alleles and COMPLEMENT[letter] not in reference.alleles:
        results.append(
            _error(
                "effect_allele_not_at_site",
                f"{effect.rsid}: the declared allele {letter} is neither at this "
                f"site ({'/'.join(reference.alleles)}) nor the complement of one",
            )
        )
        return
    marker = next((m for m in entry.markers if m.rsid == effect.rsid), None)
    table = entry.interpretation
    if marker is None or not isinstance(table, DecisionTable):
        return
    pair: list[str] = list(marker.alleles)
    counted = _on_pair(letter, pair)
    # A hand edit must not leave a table that reads another marker or allele.
    two = next((r.genotype for r in table.rules if r.outcome == "two_copies"), None)
    if table.primary_marker != effect.rsid or (
        two is not None and (counted is None or set(two) != {counted})
    ):
        results.append(
            _error(
                "effect_not_decided",
                f"the decision table reads {table.primary_marker} and counts "
                f"{two[0] if two else 'no allele'}, but the declared effect is "
                f"allele {counted or letter} of {effect.rsid}",
            )
        )
    negative = is_negative(entry.name)
    for finding in entry.evidence.findings:
        if (
            finding.support != "supports"
            or finding.rsid != effect.rsid
            or finding.allele is None
        ):
            continue
        named = _trait_allele(finding, pair, negative)
        if named is not None and named != counted:
            results.append(
                _warning(
                    "effect_disagreement",
                    f"{finding.id} may disagree with the declared effect: it names "
                    f"allele {finding.allele} of {effect.rsid}, the declaration "
                    f"counts {counted}; read it",
                )
            )


def _check_picked_paper(
    entry: TraitEntry, effect: Effect, results: list[CheckResult]
) -> None:
    """Without a PMID the run picks the effect's paper by its title: an error
    when it found none, else a warning to read it, with the sentence of that
    paper that names the allele, if the scan found one."""
    declared = next(
        (
            finding
            for finding in entry.evidence.findings
            if finding.locator == DECLARED_LOCATOR and finding.rsid == effect.rsid
        ),
        None,
    )
    if declared is None:
        results.append(
            _error(
                "effect_source_missing", "no paper found for the effect; enter a PMID"
            )
        )
        return
    source = next(s for s in entry.evidence.sources if s.id == declared.source_id)
    title = source.notes.replace(PICKED_NOTE, "").strip()
    message = (
        f"the run cited the effect to {source.name}, {title!r}; check that it "
        "states the effect (or enter a PMID)"
    )
    sentence = next(
        (
            finding.quote
            for finding in entry.evidence.findings
            if finding.source_id == source.id
            and finding.locator.endswith(SCAN_LOCATOR)
            and finding.allele == declared.allele
            and finding.quote
        ),
        None,
    )
    if sentence:
        message += f'. It says: "{sentence}"'
    results.append(_warning("effect_paper_picked", message))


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
        # A snippet may be the paper's title, so the title counts as its text.
        text = [document.title, document.abstract, document.full_text or ""]
        haystack = normalize_text(" ".join(text))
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
        if source.id.startswith("dbsnp_"):
            continue  # a dbSNP record never has a PMID
        if not source.pmid and not source.doi:
            results.append(
                _warning(
                    "source_unidentified", f"source {source.id} has no PMID or DOI"
                )
            )
