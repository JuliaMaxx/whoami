"""The sentence scan: supporting findings read from paper text by rules alone.

Contract used by ``run.py``::

    sentence_findings(seed, acquisition, resolved, sources, findings)
        -> list[Finding]
    snippets(seed, documents, resolved, rsid, first) -> [(Document, sentence)]

``snippets`` ranks sentences for the drafting prompt (see its docstring).

Every acquired paper with text is split into sentences (``split_sentences``).
A sentence becomes a candidate "supports" finding only when it

- names the marker itself: its rsID or a curator-declared allele name for it
  (``allele_aliases``); a gene name alone is not enough, since another variant
  of the same gene would be credited to this marker;
- has no negation or no-difference wording ("not associated", "did not
  differ");
- contains the trait name or one of its trait phrases (synonyms and
  ``phenotype_terms``);
- names exactly one effect allele: one declared allele name, else one letter
  in allele notation ("A allele", "G>A"), else one homozygous genotype.

The candidate then goes through ``findings.checked_finding``, the same gates a
model finding passes (quote in the text, marker and allele named, phenotype
stated, no undeclared direction), and is kept only if it is still "supports"
with an allele. Its locator ends in "(sentence scan)". A scan finding replaces
a model finding with the same quote from the same paper, keeping its id. At
most ``MAX_PER_DOCUMENT`` per paper and ``MAX_TOTAL`` per run are kept. No
model is called, so the step is deterministic and a replay reproduces it."""

import math
import re
from collections.abc import Mapping

from backend.models.trait import Allele, Finding, Source

from .acquire import names_trait_word, trait_words
from .checks import SCAN_LOCATOR, normalize_text
from .findings import (
    _token,
    aliased_letters,
    checked_finding,
    homozygous_letters,
    named_letters,
    names_marker,
    next_finding_id,
    source_id_of,
)
from .phenotype import contains_phrase
from .types import Acquisition, Document, ResolvedMarker, Seed

MAX_PER_DOCUMENT = 3
MAX_TOTAL = 10
# A sentence ends at . ? ! followed by space and anything but a lowercase letter,
# or by an rsID ("... in Asians. rs762551 was typed.").
BOUNDARY = re.compile(r"(?<=[.?!])\s+(?=[^a-z\s]|rs\d)")
# Words a sentence never ends with: "et al. Smith", "e.g. Asian", "Fig. 2".
ABBREVIATIONS = re.compile(
    r"(?:\bet al|\be\.g|\bi\.e|\bvs|\bFig|\bFigs|\bapprox|\bcf|\bca|\bNo|\bRef|"
    r"\bSupp|\b[A-Z])\.$"
)
NEGATION = re.compile(
    r"\b(?:not (?:significantly |statistically |)(?:associated|related|linked|"
    r"different|differ)|no (?:significant |statistically significant |)"
    r"(?:association|difference|effect|relationship|correlation)s?|"
    r"did not|does not|do not|was not|were not|is not|are not|neither|nor|"
    r"failed to|no longer|unrelated)\b",
    re.IGNORECASE,
)
MAX_SNIPPETS = 12
MAX_SNIPPETS_PER_PAPER = 3
MAX_SNIPPET_CHARS = 400
# Words that say how something works: a sentence with them tells a story.
MECHANISM = re.compile(
    r"\b(?:leads? to|caus\w*|reduc\w*|decreas\w*|increas\w*|lower\w*|express\w*|"
    r"enzym\w*|activit\w*|deficien\w*|inactiv\w*|metaboli\w*|break\w* down|"
    r"accumulat\w*|build\w* up|regulat\w*|inhibit\w*|"
    r"melanin|pigment\w*|function\w*|dominant\w*|recessive|determin\w*)\b",
    re.IGNORECASE,
)
# Openers of sentences about the study itself ("In the present work, we ...").
STUDY_OPENER = re.compile(
    r"\s*(?:in (?:the|this) (?:present )?(?:work|study|paper)|here,? we|"
    r"this (?:study|paper)|we (?:describe|sought|used|tested|evaluated|"
    r"propose)|the aim|our aim|to (?:investigate|determine|examine|assess)|"
    r"background|methods?|objectives?)\b",
    re.IGNORECASE,
)
# Sentences that only describe how a study was done ("We present a stratified
# analysis...", "Subjects were genotyped...").
DESIGN = re.compile(
    r"\s*(?:we (?:present|identified|performed|conducted|aimed|investigated|"
    r"examined|genotyped|recruited|analy[sz]ed|report)|"
    r"(?:subjects|participants|patients|samples) were)\b",
    re.IGNORECASE,
)
# Statistical-method talk that tells a reader nothing about the trait ("the
# power to detect causal effects was attenuated", "the rs671 genotype as an
# IV"): seen at ranks 4 and 8 of the alcohol flush run of 2026-11-19.
METHOD = re.compile(
    r"\b(?:power to detect|statistical power|instrumental variables?|"
    # "as an IV" but not the drug route ("given as an IV infusion").
    r"(?:as an?|genetic) IVs?\b(?![\s-]+(?:infusion|drip|bolus|injection|line))|"
    r"mendelian randomi[sz]ation)\b",
    re.IGNORECASE,
)
# Where one clause of a sentence ends and another begins ("..., whereas ...").
CLAUSES = re.compile(r"[;:]|,?\s+\b(?:whereas|while|but|although)\b", re.IGNORECASE)


def split_sentences(text: str) -> list[str]:
    """Sentences of a paper's text. Paragraph breaks always end one; decimals
    written with a space ("0. 15"), abbreviations and initials never do."""
    sentences: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        pieces = BOUNDARY.split(paragraph.strip())
        merged: list[str] = []
        for piece in pieces:
            if merged and (
                ABBREVIATIONS.search(merged[-1])
                or (re.search(r"\d\.$", merged[-1]) and piece[:1].isdigit())
            ):
                merged[-1] = f"{merged[-1]} {piece}"
            else:
                merged.append(piece)
        sentences.extend(" ".join(s.split()) for s in merged if s.strip())
    return sentences


def snippets(
    seed: Seed,
    documents: list[Document],
    resolved: dict[str, ResolvedMarker],
    rsid: str,
    first: Document | None = None,
) -> list[tuple[Document, str]]:
    """Up to ``MAX_SNIPPETS`` sentences for the drafting prompt, the most
    informative first. A candidate is a title or text sentence of any paper
    that names the marker ``rsid`` (the deciding one, or the first of an
    educational entry) or its gene and a trait word, and does not just
    describe the study design. ``snippet_score`` ranks them; at most
    ``MAX_SNIPPETS_PER_PAPER`` come from one paper, and a sentence that
    scores zero or less is not used."""
    if rsid not in resolved:
        return []
    words = trait_words(seed)
    scored: list[tuple[float, int, Document, str]] = []
    for document in documents:
        texts = [document.title, *split_sentences(scan_text(document))]
        for sentence in dict.fromkeys(texts):
            if (
                len(sentence) <= MAX_SNIPPET_CHARS
                and not DESIGN.match(sentence)
                and names_marker(sentence, rsid, resolved)
                and names_trait_word(sentence, words)
            ):
                score = snippet_score(sentence, seed, rsid, document, first)
                # The position keeps equal scores in paper order.
                scored.append((score, len(scored), document, sentence))
    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen: list[tuple[Document, str]] = []
    per_paper: dict[str, int] = {}
    for score, _, document, sentence in scored:
        if score <= 0 or len(chosen) == MAX_SNIPPETS:
            break
        if per_paper.get(document.id, 0) < MAX_SNIPPETS_PER_PAPER:
            chosen.append((document, sentence))
            per_paper[document.id] = per_paper.get(document.id, 0) + 1
    return chosen


def snippet_score(
    sentence: str, seed: Seed, rsid: str, document: Document, first: Document | None
) -> float:
    """How much a sentence tells the reader:

    - 3 when it names the rsID itself;
    - 2 for each different mechanism word, at most three counted;
    - minus 5 when it opens like a study description;
    - minus 5 when it talks statistical method (``METHOD``: power,
      instrumental variables, Mendelian randomization);
    - minus 3 when it names only one trait word and not the trait itself
      ("hair color" for eye colour), since it is likely about another trait;
    - up to 2 for a much-cited paper and 1 for the effect's own paper."""
    score = 0.0
    if names_marker_itself(sentence, rsid, {}):  # rs671, not rs6710
        score += 3
    mechanisms = {word.casefold() for word in MECHANISM.findall(sentence)}
    score += 2 * min(3, len(mechanisms))
    if STUDY_OPENER.match(sentence):
        score -= 5
    if METHOD.search(sentence):
        score -= 5
    if not names_the_trait(sentence, seed):
        score -= 3
    score += min(2.0, math.log10(document.cited + 1))
    if first is not None and document.id == first.id:
        score += 1
    return score


def names_the_trait(sentence: str, seed: Seed) -> bool:
    """The sentence names the trait or a synonym, or two trait words."""
    text = sentence.casefold()
    if any(name.casefold() in text for name in (seed.name, *seed.synonyms)):
        return True
    # By the first five letters and a short ending, so "flush" and "flushing"
    # count once and "color" does not match "colorectal".
    stems = {word[:5] for word in trait_words(seed)}
    found = [stem for stem in stems if re.search(rf"\b{stem}\w{{0,3}}\b", text)]
    return len(found) >= 2


def scan_text(document: Document) -> str:
    """The whole text the scan reads: abstract and full text, not capped."""
    return "\n\n".join(part for part in (document.abstract, document.full_text) if part)


def names_marker_itself(sentence: str, rsid: str, aliases: Mapping[str, str]) -> bool:
    """The sentence names the rsID or one of its declared allele names."""
    if re.search(rf"(?<![A-Za-z0-9]){rsid}(?![0-9])", sentence, re.IGNORECASE):
        return True
    return any(_token(name).search(sentence) for name in aliases)


def trait_phrase(sentence: str, seed: Seed) -> str | None:
    """The first of the trait name and its trait phrases the sentence uses."""
    return next(
        (
            term
            for term in (seed.name, *seed.trait_terms)
            if contains_phrase(sentence, term)
        ),
        None,
    )


def effect_letter(sentence: str, phrase: str, aliases: dict[str, Allele]) -> str | None:
    """The one allele the sentence ties to the effect, or None when it names
    none or several. Declared allele names come first; when the sentence names
    two of them ("*1A ... rapid, whereas *1F ... slow"), the clause that holds
    the trait phrase decides."""
    aliased = aliased_letters(sentence, aliases)
    if len(aliased) == 1:
        return next(iter(aliased))
    if len(aliased) > 1:
        clauses = [c for c in CLAUSES.split(sentence) if contains_phrase(c, phrase)]
        letters = {
            letter for clause in clauses for letter in aliased_letters(clause, aliases)
        }
        return next(iter(letters)) if len(clauses) == 1 and len(letters) == 1 else None
    named = named_letters(sentence)
    if named:
        return next(iter(named)) if len(named) == 1 else None
    homozygous = homozygous_letters(sentence)
    return next(iter(homozygous)) if len(homozygous) == 1 else None


def sentence_findings(
    seed: Seed,
    acquisition: Acquisition,
    resolved: dict[str, ResolvedMarker],
    sources: list[Source],
    findings: list[Finding],
) -> list[Finding]:
    """``findings`` with the scan's supporting findings merged in."""
    source_ids = {source.id for source in sources}
    by_quote = {
        (finding.source_id, normalize_text(finding.quote)): index
        for index, finding in enumerate(findings)
        if finding.quote
    }
    merged = list(findings)
    next_id = next_finding_id(findings)
    total = 0
    for document in acquisition.documents:
        source_id = source_id_of(document)
        text = scan_text(document)
        if not text or source_id not in source_ids:
            continue
        kept = 0
        for sentence in split_sentences(text):
            if kept >= MAX_PER_DOCUMENT or total >= MAX_TOTAL:
                break
            finding = _scan_sentence(
                sentence, document, text, seed, resolved, source_id
            )
            if finding is None:
                continue
            key = (source_id, normalize_text(sentence))
            if key in by_quote:
                index = by_quote[key]
                if merged[index].support == "supports" and merged[index].allele:
                    continue  # the model already read it the same way
                merged[index] = finding.model_copy(update={"id": merged[index].id})
            else:
                merged.append(finding.model_copy(update={"id": f"f{next_id}"}))
                by_quote[key] = len(merged) - 1
                next_id += 1
            kept += 1
            total += 1
    return merged


def _scan_sentence(
    sentence: str,
    document: Document,
    text: str,
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    source_id: str,
) -> Finding | None:
    if NEGATION.search(sentence):
        return None
    phrase = trait_phrase(sentence, seed)
    if phrase is None:
        return None
    for rsid in resolved:
        aliases = seed.allele_aliases.get(rsid, {})
        if not names_marker_itself(sentence, rsid, aliases):
            continue
        letter = effect_letter(sentence, phrase, aliases)
        if letter is None:
            continue
        finding = checked_finding(
            {
                "statement": sentence,
                "quote": sentence,
                "support": "supports",
                "rsid": rsid,
                "allele": letter,
                "phenotype": phrase,
            },
            "f0",
            source_id,
            document,
            text,
            resolved,
            Acquisition(),  # a rejected candidate is not worth a warning
            seed=seed,
        )
        if finding and finding.support == "supports" and finding.allele:
            return finding.model_copy(
                update={"locator": finding.locator + SCAN_LOCATOR}
            )
    return None
