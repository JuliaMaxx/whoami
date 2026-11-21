"""Seed suggestions: what a run proposes for the curator to accept.

Contract used by ``run.py``::

    suggest_seed(seed, acquisition, resolved) -> list[Suggestion]

Every suggestion carries the sentences it rests on, so the curator decides
from them without opening a paper; nothing is applied until a curator accepts
it (``seeds.apply_suggestions``). Ranked by the number of papers that use it.

- **effect** (only while the seed declares none): an allele that a supporting
  finding names for a resolved marker (sentence scan, model or GWAS row), on
  the forward strand, with its paper's PMID. The curator reads the sentence
  and enters a short result for each genotype.

- **marker**: an rsID in a sentence that also names the trait (its name or a
  trait phrase), or the lead marker of a significant GWAS row, not yet in the
  seed. Markers are never added to a run without the curator.
- **paper**: a paper whose title or abstract names a marker and the trait, not
  yet a seed paper (at most ``MAX_PAPERS``).
- **gwas_term**: a GWAS Catalog trait label from the discovery search.
- **phenotype_term**: a word of speed or amount directly before words of the
  trait ("rapid caffeine metabolizers" -> "rapid caffeine metabolizer") in a
  sentence about a marker. Whether it is the trait's own direction is the
  curator's call; other such phrases of the same sentence are shown with it.
- **allele_alias**: a star-allele name ("*1A") in a sentence about a marker.
  Its letter is pre-filled only when the papers state exactly one ("-163C>A
  ... *1F"); when they state several, the note says so; a letter is never
  applied without the curator."""

import re
from collections.abc import Sequence

from backend.models.trait import Finding

from .assemble import palindromic_warning, studied_alleles
from .findings import (
    _allele_patterns,
    named_letters,
    names_marker,
    relevance,
    source_id_of,
)
from .phenotype import (
    DIRECTION_WORDS,
    GENERIC_WORDS,
    contains_phrase,
    phrase_words,
)
from .sentences import NEGATION, scan_text, split_sentences
from .templates import on_pair
from .types import (
    Acquisition,
    Document,
    GwasAssociation,
    ResolvedMarker,
    Seed,
    Suggestion,
    SuggestionEvidence,
)

MAX_EVIDENCE = 3
MAX_PER_KIND = 8
MAX_PAPERS = 5
PHRASE_WORDS = 2  # words of the trait after the direction word
RSID = re.compile(r"(?<![A-Za-z0-9])rs\d{2,}(?![0-9])", re.IGNORECASE)
STAR = re.compile(r"\*\d+[A-Z]?(?![A-Za-z0-9])")


def suggest_seed(
    seed: Seed,
    acquisition: Acquisition,
    resolved: dict[str, ResolvedMarker],
    findings: Sequence[Finding] = (),
) -> list[Suggestion]:
    sentences = [
        (document, sentence)
        for document in acquisition.documents
        for sentence in split_sentences(scan_text(document))
    ]
    return [
        *_effects(seed, acquisition, resolved, findings),
        *_markers(seed, sentences, acquisition.associations),
        *_papers(seed, acquisition.documents, resolved),
        *[
            Suggestion(kind="gwas_term", value=label)
            for label in acquisition.gwas_labels[:MAX_PER_KIND]
        ],
        *_phrases(seed, sentences, resolved),
        *_aliases(seed, sentences, resolved),
    ]


class _Tally:
    """Suggestions of one kind, counted by paper, with a few sentences each."""

    def __init__(self) -> None:
        self.papers: dict[str, set[str]] = {}
        self.evidence: dict[str, list[SuggestionEvidence]] = {}

    def add(self, value: str, document: Document, sentence: str) -> None:
        self.add_evidence(
            value,
            SuggestionEvidence(
                sentence=sentence,
                source_id=source_id_of(document),
                title=document.title,
                pmid=document.pmid,
            ),
        )

    def add_evidence(self, value: str, evidence: SuggestionEvidence) -> None:
        source_id = evidence.source_id
        self.papers.setdefault(value, set()).add(source_id)
        kept = self.evidence.setdefault(value, [])
        if len(kept) < MAX_EVIDENCE and all(e.source_id != source_id for e in kept):
            kept.append(evidence)

    def ranked(self) -> list[str]:
        return sorted(self.papers, key=lambda value: -len(self.papers[value]))[
            :MAX_PER_KIND
        ]


def _names_trait(sentence: str, seed: Seed) -> bool:
    return any(contains_phrase(sentence, t) for t in (seed.name, *seed.trait_terms))


def _about_marker(
    sentence: str, seed: Seed, resolved: dict[str, ResolvedMarker]
) -> list[str]:
    """The resolved markers a sentence names (rsID, gene or a declared name)."""
    return [
        rsid
        for rsid in resolved
        if names_marker(sentence, rsid, resolved)
        or any(name in sentence for name in seed.allele_aliases.get(rsid, {}))
    ]


def _effects(
    seed: Seed,
    acquisition: Acquisition,
    resolved: dict[str, ResolvedMarker],
    findings: Sequence[Finding],
) -> list[Suggestion]:
    """Each allele that a supporting finding names for a resolved marker (from
    the sentence scan, the model or a GWAS row), with the sentences behind it;
    only while the seed declares no effect. A letter that is not at the site
    but whose complement is becomes the forward-strand letter, with a note."""
    if seed.effect is not None:
        return []
    titles = {source_id_of(d): (d.title, d.pmid) for d in acquisition.documents}
    for association in acquisition.associations:
        if association.study_accession:
            titles.setdefault(
                f"gwas_{association.study_accession}",
                (f"GWAS Catalog study {association.study_accession}", association.pmid),
            )
    tally = _Tally()
    flipped: set[str] = set()
    palindromic: set[str] = set()  # A/T or C/G: the strand is not in the letters
    pmids: dict[str, str] = {}
    for finding in findings:
        marker = resolved.get(finding.rsid or "")
        if finding.support != "supports" or not finding.allele or marker is None:
            continue
        # The letter the run would count: a reverse-strand report becomes the
        # forward letter, exactly as ``studied_alleles`` reads it.
        try:
            pair, _ = studied_alleles(marker, finding.allele)
        except ValueError:
            continue  # not at the site
        letter = on_pair(finding.allele, pair)
        if letter is None:
            continue
        value = f"{marker.rsid} {letter}"
        if letter != finding.allele:
            flipped.add(value)
        if palindromic_warning(marker.rsid, pair):
            palindromic.add(value)
        title, pmid = titles.get(finding.source_id, ("", None))
        if pmid is None and finding.source_id.startswith("pmid_"):
            pmid = finding.source_id.removeprefix("pmid_")
        if pmid:
            pmids.setdefault(value, pmid)
        tally.add_evidence(
            value,
            SuggestionEvidence(
                sentence=finding.quote or finding.statement,
                source_id=finding.source_id,
                title=title,
                pmid=pmid,
            ),
        )
    named: dict[str, set[str]] = {}
    for value in tally.papers:
        rsid, base = value.split()
        named.setdefault(rsid, set()).add(base)
    suggestions = []
    for value in tally.ranked():
        rsid, base = value.split()
        notes = []
        if value in flipped:
            notes.append("a paper reports it on the reverse strand")
        if value in palindromic:
            notes.append("A/T or C/G site: check the strand in the paper")
        others = sorted(named[rsid] - {base})
        if others:
            notes.append(f"other findings name {', '.join(others)}: read them")
        if value not in pmids:
            notes.append("no PMID: choose the paper yourself")
        suggestions.append(
            Suggestion(
                kind="effect",
                value=value,
                rsid=rsid,
                letter=base,  # type: ignore[arg-type]  # one of A, C, G, T
                pmid=pmids.get(value),
                papers=len(tally.papers[value]),
                question=f"Is {base} of {rsid} the allele that decides "
                f"{seed.name}? Enter a result for each genotype.",
                note="; ".join(notes) or None,
                evidence=tally.evidence[value],
            )
        )
    return suggestions


def _gwas_sentence(association: GwasAssociation) -> str:
    """One line a curator can read for a GWAS row."""
    allele = association.effect_allele
    subject = (
        f"the {allele} allele of {association.rsid}" if allele else association.rsid
    )
    trait = association.reported_trait or association.efo_trait or "the trait"
    details = f" (p = {association.p_value})" if association.p_value else ""
    return f"GWAS Catalog: {subject} is associated with {trait}{details}."


def _markers(
    seed: Seed,
    sentences: list[tuple[Document, str]],
    associations: list[GwasAssociation] | None = None,
) -> list[Suggestion]:
    tally = _Tally()
    known = {rsid.lower() for rsid in seed.marker_rsids}
    for document, sentence in sentences:
        if NEGATION.search(sentence) or not _names_trait(sentence, seed):
            continue
        for rsid in {m.group(0).lower() for m in RSID.finditer(sentence)} - known:
            tally.add(rsid, document, sentence)
    # GWAS lead markers (only genome-wide significant rows are acquired) are
    # offered, never added: the curator chooses the markers. Their line is
    # catalog data, not a quote, so it has its own source id after the papers'
    # sentences and no PMID link.
    for association in associations or []:
        rsid = (association.rsid or "").lower()
        if not rsid or rsid in known:
            continue
        accession = association.study_accession
        tally.add_evidence(
            rsid,
            SuggestionEvidence(
                sentence=_gwas_sentence(association),
                source_id=f"gwas_{accession}" if accession else "gwas_catalog",
                title=f"GWAS Catalog study {accession}" if accession else "",
            ),
        )
    return [
        Suggestion(
            kind="marker",
            value=rsid,
            papers=len(tally.papers[rsid]),
            question=f"Explain {rsid} for {seed.name}?",
            evidence=tally.evidence[rsid],
        )
        for rsid in tally.ranked()
    ]


def _stated_letter(sentence: str, stars: list[str]) -> tuple[str, str] | None:
    """(star name, letter) when a sentence states one letter in allele
    notation ("-163C>A") and a star name: the name nearest to the notation
    gets the letter ("-163C>A ... previously defined CYP1A2*1F ... *30")."""
    stated = named_letters(sentence)
    if len(stated) != 1:
        return None
    [letter] = stated
    where = min(
        match.start()
        for pattern in _allele_patterns(letter)
        for match in pattern.finditer(sentence)
    )
    nearest = min(stars, key=lambda star: abs(sentence.index(star) - where))
    return nearest, letter


def _papers(
    seed: Seed, documents: list[Document], resolved: dict[str, ResolvedMarker]
) -> list[Suggestion]:
    known = set(seed.paper_pmids)
    picked: list[Suggestion] = []
    for document in documents:
        if not document.pmid or document.pmid in known:
            continue
        head = f"{document.title} {document.abstract}"
        # A marker by rsID, or its gene with a word of variation: a paper on
        # the enzyme in newborns names the gene but no variant.
        names_a_marker = bool(RSID.search(head)) or (
            relevance(document, seed, resolved) is not None
        )
        if not (names_a_marker and _names_trait(head, seed)):
            continue
        sentence = next(
            (
                s
                for s in split_sentences(scan_text(document))
                if _names_trait(s, seed)
                and (
                    RSID.search(s)
                    or any(names_marker(s, r, resolved) for r in resolved)
                )
            ),
            document.title,
        )
        picked.append(
            Suggestion(
                kind="paper",
                value=document.pmid,
                papers=1,
                question="Always read this paper for the trait?",
                evidence=[
                    SuggestionEvidence(
                        sentence=sentence,
                        source_id=source_id_of(document),
                        title=document.title,
                        pmid=document.pmid,
                    )
                ],
            )
        )
        if len(picked) == MAX_PAPERS:
            break
    return picked


def trait_words(seed: Seed) -> set[str]:
    """The words of the trait's names that carry meaning ("caffeine",
    "metabolism", "coffee"), without words of direction."""
    words = {w for name in (seed.name, *seed.synonyms) for w in phrase_words(name)}
    return words - DIRECTION_WORDS - GENERIC_WORDS


def direction_phrases(sentence: str, seed: Seed) -> list[str]:
    """Phrases of a direction word followed by words of the trait: "rapid
    caffeine metabolizers" -> "rapid caffeine metabolizer"."""
    heads = trait_words(seed)
    words = phrase_words(sentence)
    found: list[str] = []
    for index, word in enumerate(words):
        following = words[index + 1 : index + 1 + PHRASE_WORDS]
        if word in DIRECTION_WORDS and following and following[0] in heads:
            found.append(" ".join([word, *following]))
    return list(dict.fromkeys(found))


def _phrases(
    seed: Seed,
    sentences: list[tuple[Document, str]],
    resolved: dict[str, ResolvedMarker],
) -> list[Suggestion]:
    tally = _Tally()
    declared = [seed.name, *seed.trait_terms]
    neighbours: dict[str, set[str]] = {}
    for document, sentence in sentences:
        if NEGATION.search(sentence) or not _about_marker(sentence, seed, resolved):
            continue
        phrases = direction_phrases(sentence, seed)
        for phrase in phrases:
            if any(contains_phrase(term, phrase) for term in declared):
                continue
            tally.add(phrase, document, sentence)
            neighbours.setdefault(phrase, set()).update(
                p for p in phrases if p != phrase
            )
    suggestions = []
    for phrase in tally.ranked():
        others = sorted(neighbours.get(phrase, ()))
        suggestions.append(
            Suggestion(
                kind="phenotype_term",
                value=phrase,
                papers=len(tally.papers[phrase]),
                question=f'Does "{phrase}" mean the same direction as '
                f'"{seed.name}"?',
                note=(
                    f"the same sentence also says: {', '.join(others)}"
                    if others
                    else None
                ),
                evidence=tally.evidence[phrase],
            )
        )
    return suggestions


def _aliases(
    seed: Seed,
    sentences: list[tuple[Document, str]],
    resolved: dict[str, ResolvedMarker],
) -> list[Suggestion]:
    tally = _Tally()
    rsid_of: dict[str, str] = {}
    letters: dict[str, dict[str, list[SuggestionEvidence]]] = {}
    used: set[str] = set()  # names a sentence ties to the trait
    for document, sentence in sentences:
        markers = _about_marker(sentence, seed, resolved)
        stars = list(dict.fromkeys(STAR.findall(sentence)))
        if not markers or not stars:
            continue
        about_trait = _names_trait(sentence, seed) or bool(
            direction_phrases(sentence, seed)
        )
        for star in stars:
            if star in seed.allele_aliases.get(markers[0], {}):
                continue
            rsid_of.setdefault(star, markers[0])
            tally.add(star, document, sentence)
            if about_trait:
                used.add(star)
        tied = _stated_letter(sentence, stars)
        if tied is not None:
            named, letter = tied
            letters.setdefault(named, {}).setdefault(letter, []).append(
                SuggestionEvidence(
                    sentence=sentence,
                    source_id=source_id_of(document),
                    title=document.title,
                    pmid=document.pmid,
                )
            )
    suggestions = []
    # Only names some sentence uses about the trait; a nomenclature list of
    # star alleles ("*13, *21, *24") is not.
    for star in [star for star in tally.ranked() if star in used]:
        stated = letters.get(star, {})
        evidence = list(tally.evidence[star])
        for items in stated.values():
            evidence += [e for e in items if e not in evidence][:1]
        prefilled: str | None = None
        if len(stated) == 1:
            prefilled, note = next(iter(stated)), "a paper states this letter"
        elif stated:
            note = "papers state different letters: " + ", ".join(sorted(stated))
        else:
            note = "no paper states its letter; check it elsewhere"
        suggestions.append(
            Suggestion(
                kind="allele_alias",
                value=star,
                rsid=rsid_of[star],
                letter=prefilled,  # type: ignore[arg-type]  # one of A, C, G, T
                papers=len(tally.papers[star]),
                question=f"Which allele of {rsid_of[star]} is {star}?",
                note=note,
                evidence=evidence,
            )
        )
    return suggestions
