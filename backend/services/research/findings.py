"""Findings and sources from the acquisition.

Contract used by ``run.py``::

    structured_findings(seed, acquisition, resolved) -> (sources, findings)
    pick_paper(seed, documents, resolved) -> Document | None

- Sources: one ``dbsnp_<rsid>`` source per resolved marker and one per
  document (id ``pmid_<pmid>`` or the document id), with reference text built
  from authors, year, journal, DOI and PMID.
- Structured findings come from GWAS association rows (rsID, effect allele,
  reported trait, p-value, sample) with ``locator`` naming the association id;
  a finding for a marker that is not resolved is kept as ``context``.
  A GWAS row "supports" only when its own reported trait matches the seed name
  or a synonym; the searched ontology term is shared by every row it returned.
- ``checked_finding`` validates a candidate finding read from a paper (the
  sentence scan's): it needs a verbatim ``quote`` of at least eight words
  that is found in the document text, otherwise it is dropped. A
  "supports" finding with an allele keeps them only when its quote names the
  marker (rsID or gene) and ties the allele letter to an effect ("A allele",
  "-13910T", the changed side of "G>A", a homozygous "A/A genotype" or a
  curator-declared allele name such as "*1F"; a complement only with a
  reverse-strand warning). A "supports" or "contradicts" finding stays one only
  when it names a listed marker, its quote names that marker or gene and states
  its phenotype, and the phenotype is the trait (``phenotype.about_trait``);
  otherwise it becomes "context" without an allele, so the evidence note never
  counts a study of another trait. The locator is where the quote was found
  ("Abstract" or "Full text"). Finding ids continue the ``f<n>``
  sequence."""

import re
from typing import Any, cast

from backend.models.trait import Allele, Finding, Source, Support

from .acquire import names_trait_word, trait_words
from .checks import normalize_text
from .phenotype import about_trait, quote_states_phenotype, undeclared_direction
from .types import Acquisition, Document, GwasAssociation, ResolvedMarker, Seed

MIN_QUOTE_WORDS = 8  # a shorter quote ("ALDH2") proves nothing
SUPPORTS = ("supports", "contradicts", "context")
ALLELES = ("A", "C", "G", "T")
COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}
GWAS_CATALOG = "https://www.ebi.ac.uk/gwas/"
FINDING_ID = re.compile(r"f(\d+)")
VARIATION = re.compile(
    r"\b(?:polymorphisms?|genotyp\w*|alleles?|allelic|variants?|SNPs?|haplotypes?"
    r"|mutations?|homozygo\w*|heterozygo\w*|carriers?)\b",
    re.IGNORECASE,
)
# A group named as the reference of a comparison, not as the effect group.
COMPARISON = re.compile(
    r"\b(?:compared (?:with|to)|than|versus|vs\.?|relative to|reference)\W*"
    r"(?:\w+\W+){0,3}$",
    re.IGNORECASE,
)


def structured_findings(
    seed: Seed, acquisition: Acquisition, resolved: dict[str, ResolvedMarker]
) -> tuple[list[Source], list[Finding]]:
    """Deterministic sources and findings: markers, GWAS rows, seed papers."""
    sources = [dbsnp_source(marker) for marker in resolved.values()]
    sources.extend(paper_source(document) for document in acquisition.documents)
    fetched = {document.pmid for document in acquisition.documents if document.pmid}
    # Only the study's own trait counts: every row under a searched ontology
    # term carries that term, so comparing it would make every row "supports".
    terms = [seed.name, *seed.trait_terms]
    # The deciding marker's rows are about the trait when their trait is its
    # name, a synonym, a phenotype term or a GWAS term the curator chose.
    # GWAS terms count only for that marker: rows of other markers under a
    # searched term may well be about a neighbouring trait. Its rows found
    # only by the search by rsID join only when they are about the trait.
    primary = seed.effect.rsid if seed.effect is not None else None
    marker_terms = [*terms, *seed.gwas_terms]

    def about(association: GwasAssociation) -> bool:
        own = association.rsid == primary
        return gwas_hit(association, marker_terms if own else terms, resolved)

    known = {association.association_id for association in acquisition.associations}
    marker_rows = [
        association
        for association in acquisition.marker_associations
        if association.association_id not in known and about(association)
    ]
    rows = [*acquisition.associations, *marker_rows]
    studies: dict[str, Source] = {}
    for association in rows:
        if association.pmid not in fetched:
            source = study_source(association)
            studies.setdefault(source.id, source)
    sources.extend(studies.values())

    findings: list[Finding] = []
    for marker in resolved.values():
        findings.append(marker_finding(f"f{len(findings) + 1}", marker))
    for association in rows:
        if association.rsid is None:
            continue
        supports = about(association)
        if association.pmid in fetched:
            source_id = f"pmid_{association.pmid}"
        else:
            source_id = study_source(association).id
        findings.append(
            association_finding(
                f"f{len(findings) + 1}",
                association,
                source_id,
                "supports" if supports else "context",
            )
        )
    for document in acquisition.documents:
        if document.origin == "seed":
            findings.append(
                Finding(
                    id=f"f{len(findings) + 1}",
                    source_id=source_id_of(document),
                    statement=document.title,
                    locator="Title",
                    support="context",
                )
            )
    return sources, findings


def gwas_hit(
    association: GwasAssociation, terms: list[str], resolved: dict[str, ResolvedMarker]
) -> bool:
    """A row of a resolved marker whose own reported trait is the trait: its
    name, a synonym, a phenotype term or a GWAS term (``_overlap``)."""
    return (
        association.rsid in resolved
        and bool(association.reported_trait)
        and any(_overlap(term, association.reported_trait) for term in terms)
    )


def pick_paper(
    seed: Seed, documents: list[Document], resolved: dict[str, ResolvedMarker]
) -> Document | None:
    """The paper the effect is cited to when the curator gave no PMID: the
    first whose title names the deciding marker (rsID or gene) and a trait
    word; when no title does, the first whose title has a trait word and
    whose abstract names the marker (lactase papers rarely put rs4988235 or
    MCM6 in the title). The seed's papers come first, then the others, most
    cited first."""
    if seed.effect is None or seed.effect.rsid not in resolved:
        return None  # an unresolved marker is its own error; no PMID fixes it
    rsid = seed.effect.rsid
    words = trait_words(seed)
    seeds = [d for d in documents if d.origin == "seed"]
    others = [d for d in documents if d.origin != "seed"]
    others.sort(key=lambda document: -document.cited)  # stable: ties keep order
    ordered = [
        d for d in [*seeds, *others] if d.pmid and names_trait_word(d.title, words)
    ]
    return next(
        (d for d in ordered if names_marker(d.title, rsid, resolved)),
        next((d for d in ordered if names_marker(d.abstract, rsid, resolved)), None),
    )


def _overlap(term: str, trait: str) -> bool:
    """Case-insensitive containment: a seed name or synonym inside the
    catalog's trait label, or a label of two words or more inside the name
    (a one-word label such as "Alcohol" is not "Alcohol Flush Reaction")."""
    first, second = term.casefold(), trait.casefold()
    return first in second or (len(second.split()) > 1 and second in first)


# -- sources ----------------------------------------------------------------


def dbsnp_source(marker: ResolvedMarker) -> Source:
    return Source(
        id=f"dbsnp_{marker.rsid}",
        name=f"dbSNP {marker.rsid}",
        url=f"https://www.ncbi.nlm.nih.gov/snp/{marker.rsid}",
        reference=f"NCBI dbSNP, RefSNP {marker.rsid}",
        notes="Marker placements and alleles.",
    )


def source_id_of(document: Document) -> str:
    return f"pmid_{document.pmid}" if document.pmid else document.id


def paper_source(document: Document) -> Source:
    reference = " ".join(part for part in (document.journal, document.year) if part)
    if document.volume:
        reference += f"; {document.volume}"
        if document.pages:
            reference += f":{document.pages}"
    return Source(
        id=source_id_of(document),
        name=citation_name(document),
        url=document.url,
        reference=reference or "Europe PMC record",
        notes=document.title,
        doi=document.doi,
        pmid=document.pmid,
    )


def citation_name(document: Document) -> str:
    """``Crabb et al. 1989`` from Europe PMC's ``authorString``."""
    authors = [a.strip() for a in document.authors.rstrip(".").split(",")]
    surnames = [_surname(author) for author in authors if author]
    if not surnames:
        who = "Anonymous"
    elif len(surnames) == 1:
        who = surnames[0]
    elif len(surnames) == 2:
        who = f"{surnames[0]} and {surnames[1]}"
    else:
        who = f"{surnames[0]} et al."
    return f"{who} {document.year}" if document.year else who


def _surname(author: str) -> str:
    """``Davey Smith G`` -> ``Davey Smith``; a consortium name stays whole."""
    words = author.split()
    if len(words) > 1 and words[-1].isupper() and len(words[-1]) <= 3:
        words.pop()
    return " ".join(words)


def study_source(association: GwasAssociation) -> Source:
    """The GWAS Catalog study page, for associations whose paper was not fetched."""
    accession = association.study_accession
    trait = association.reported_trait or association.efo_trait or "the searched trait"
    notes = f"Associations reported for {trait}."
    if association.sample:
        notes += f" Sample: {association.sample}."
    if accession is None:
        return Source(
            id="gwas_catalog",
            name="GWAS Catalog",
            url=GWAS_CATALOG,
            reference="NHGRI-EBI GWAS Catalog",
            notes=notes,
            pmid=association.pmid,
        )
    return Source(
        id=f"gwas_{accession}",
        name=f"GWAS Catalog study {accession}",
        url=f"https://www.ebi.ac.uk/gwas/studies/{accession}",
        reference=f"NHGRI-EBI GWAS Catalog, study {accession}",
        notes=notes,
        pmid=association.pmid,
    )


# -- structured findings ----------------------------------------------------


def marker_finding(finding_id: str, marker: ResolvedMarker) -> Finding:
    reference = marker.reference_allele
    alternate = next((a for a in marker.alleles if a != reference), marker.alleles[-1])
    where = marker.gene or "an intergenic region"
    return Finding(
        id=finding_id,
        source_id=f"dbsnp_{marker.rsid}",
        statement=f"{marker.rsid} is a {reference} to {alternate} change in {where}.",
        locator="RefSNP record",
        support="context",
        rsid=marker.rsid,
    )


def association_finding(
    finding_id: str, association: GwasAssociation, source_id: str, support: Support
) -> Finding:
    rsid = association.rsid or ""
    allele = association.effect_allele if association.effect_allele in ALLELES else None
    trait = association.reported_trait or association.efo_trait or "the searched trait"
    if allele:
        subject = f"the {allele} allele of {rsid}"
    else:
        subject = f"{rsid} (effect allele not reported)"
    details = [f"p = {association.p_value}"] if association.p_value else []
    if association.odds_ratio:
        details.append(f"odds ratio {association.odds_ratio}")
    if association.beta:
        details.append(f"effect {association.beta}")
    if association.sample:
        details.append(f"sample: {association.sample}")
    statement = f"In the GWAS Catalog, {subject} is associated with {trait}"
    if details:
        statement += f" ({'; '.join(details)})"
    locator = f"GWAS Catalog association {association.association_id}"
    if association.study_accession:
        locator += f", study {association.study_accession}"
    return Finding(
        id=finding_id,
        source_id=source_id,
        statement=statement + ".",
        locator=locator,
        support=support,
        rsid=rsid,
        allele=cast(Allele, allele) if allele else None,
        phenotype=association.reported_trait or None,
        population=association.sample,
    )


def relevance(
    document: Document, seed: Seed, resolved: dict[str, ResolvedMarker]
) -> int | None:
    """How directly a searched paper is about the markers, from its title and
    abstract: 0 names an rsID, 1 names a marker's gene together with a
    word of variation ("polymorphism", "genotype", "allele", ...), None neither
    (a paper about caffeine in broilers is not read)."""
    text = f"{document.title} {document.abstract}"
    rsids = {*resolved, *seed.marker_rsids}
    if any(
        re.search(rf"(?<![A-Za-z0-9]){rsid}(?![0-9])", text, re.IGNORECASE)
        for rsid in rsids
    ):
        return 0
    genes = {marker.gene for marker in resolved.values() if marker.gene}
    names_gene = any(
        re.search(rf"(?<![A-Za-z0-9]){re.escape(gene)}(?![0-9])", text)
        for gene in genes
    )
    return 1 if names_gene and VARIATION.search(text) else None


def next_finding_id(findings: list[Finding]) -> int:
    numbers = [int(m.group(1)) for f in findings if (m := FINDING_ID.fullmatch(f.id))]
    return max(numbers, default=0) + 1


def checked_finding(
    item: Any,
    finding_id: str,
    source_id: str,
    document: Document,
    text: str,
    resolved: dict[str, ResolvedMarker],
    acquisition: Acquisition,
    *,
    seed: Seed,
) -> Finding | None:
    """One candidate finding (a model reply item or a sentence-scan candidate),
    validated; None (with a warning) when it cannot be trusted.

    A "supports" finding stays one only when its quote ties the allele to the
    marker (``quote_names``) and states its phenotype (or, for the trait itself,
    the trait name or a synonym); otherwise it becomes context without allele."""
    if not isinstance(item, dict):
        return None
    statement, quote = _clean(item.get("statement")), _clean(item.get("quote"))
    if not statement or not quote:
        acquisition.warnings.append(
            f"{document.id}: a model finding without a statement or quote was dropped"
        )
        return None
    if normalize_text(quote) not in normalize_text(text):
        acquisition.warnings.append(
            f"{document.id}: a model finding was dropped because its quote is not "
            f"in the text: {quote[:80]!r}"
        )
        return None
    if len(quote.split()) < MIN_QUOTE_WORDS:
        acquisition.warnings.append(
            f"{document.id}: a model finding was dropped because its quote is "
            f"shorter than {MIN_QUOTE_WORDS} words: {quote[:80]!r}"
        )
        return None
    rsid, allele = _clean(item.get("rsid")).lower(), _clean(item.get("allele")).upper()
    if rsid not in resolved:
        rsid, allele = "", ""  # an allele of a foreign marker means nothing here
    if allele not in ALLELES:
        allele = ""
    if rsid and not (
        names_marker(quote, rsid, resolved)
        or names_marker(f"{document.title} {document.abstract}", rsid, resolved)
    ):
        acquisition.warnings.append(
            f"{document.id}: {rsid} was removed from a model finding because "
            f"neither its quote nor the paper's abstract names the marker or its "
            f"gene: {quote[:80]!r}"
        )
        rsid, allele = "", ""
    support = _clean(item.get("support")).lower()
    if support not in SUPPORTS:
        support = "context"
    phenotype = _clean(item.get("phenotype"))
    if support != "context":
        problem = _not_evidence(quote, rsid, phenotype, resolved, seed)
        if problem:
            acquisition.warnings.append(
                f"{document.id}: a {support} model finding became context because "
                f"{problem}: {quote[:80]!r}"
            )
            support, allele = "context", ""
    aliases = seed.allele_aliases.get(rsid, {})
    if support == "supports" and rsid:
        aliased = aliased_letters(quote, aliases)
        if len(aliased) == 1:
            [letter] = aliased
            if allele and allele != letter:
                acquisition.warnings.append(
                    f"{document.id}: the quote names {rsid} allele {letter} by a "
                    f"curator-declared allele name; the model's allele {allele} "
                    f"was replaced: {quote[:80]!r}"
                )
            allele = letter
        elif not allele:
            homozygous = homozygous_letters(quote)
            if len(homozygous) == 1 and not named_letters(quote) - homozygous:
                [allele] = homozygous
                acquisition.warnings.append(
                    f"{document.id}: allele {allele} of {rsid} was read from the "
                    f"homozygous genotype the quote names: {quote[:80]!r}"
                )
    if support == "supports" and allele:
        named = quote_names(quote, rsid, allele, resolved, aliases)
        if named is None:
            acquisition.warnings.append(
                f"{document.id}: a supporting model finding became context because "
                f"its quote does not name {rsid or 'the marker'} with allele "
                f"{allele} as an effect allele: {quote[:80]!r}"
            )
            support, allele = "context", ""
        elif named != allele:
            acquisition.warnings.append(
                f"{document.id}: the quote of a supporting model finding names "
                f"{named}, the complement of allele {allele} at {rsid}; check that "
                f"the paper reports the reverse strand: {quote[:80]!r}"
            )
    if support == "supports" and allele:
        undeclared = undeclared_direction(quote, seed.name, seed.trait_terms)
        if undeclared:
            acquisition.warnings.append(
                f"{document.id}: allele {allele} of a supporting model finding was "
                f"dropped because the quote gives the trait a direction "
                f"({', '.join(sorted(undeclared))}) no trait phrase declares; add "
                f"the phrase to the seed's phenotype_terms if it is the trait's own "
                f"direction: {quote[:80]!r}"
            )
            allele = ""
    if support == "contradicts" and allele:
        if quote_names(quote, rsid, allele, resolved, aliases) is None:
            allele = ""  # an unverified letter is never shown as a finding's allele
    # The locator is where the quote was found, not what the model claims.
    in_abstract = normalize_text(quote) in normalize_text(document.abstract)
    return Finding(
        id=finding_id,
        source_id=source_id,
        statement=statement,
        locator="Abstract" if in_abstract else "Full text",
        support=cast(Support, support),
        rsid=rsid or None,
        allele=cast(Allele, allele) if allele else None,
        phenotype=phenotype or None,
        population=_clean(item.get("population")) or None,
        quote=quote,
    )


def names_marker(text: str, rsid: str, resolved: dict[str, ResolvedMarker]) -> bool:
    """The text names the marker by its rsID (any case) or its gene symbol
    (exact case: the gene CLOCK, not the word "clock")."""
    marker = resolved.get(rsid)
    if marker is None:
        return False
    edge = r"(?<![A-Za-z0-9])"
    if re.search(rf"{edge}{re.escape(rsid)}(?![0-9])", text, re.IGNORECASE):
        return True
    gene = marker.gene
    return bool(gene) and bool(
        re.search(rf"{edge}{re.escape(str(gene))}(?![0-9])", text)
    )


def _not_evidence(
    quote: str,
    rsid: str,
    phenotype: str,
    resolved: dict[str, ResolvedMarker],
    seed: Seed,
) -> str | None:
    """Why a "supports" or "contradicts" finding is not evidence about a listed
    marker and the trait, or None when it is. Only such findings are counted
    by the evidence note of the public pages."""
    if not rsid:
        return "it names no listed marker"
    if not names_marker(quote, rsid, resolved):
        return f"its quote does not name {rsid} or its gene"
    if not (
        phenotype
        and quote_states_phenotype(quote, phenotype, seed.name, seed.trait_terms)
    ):
        return f"its quote does not state its phenotype {phenotype or '(none given)'!r}"
    if not about_trait(phenotype, seed.name, seed.trait_terms):
        return f"its phenotype {phenotype!r} is not the trait"
    return None


def _token(name: str) -> re.Pattern[str]:
    """An allele name as a whole token: "*1F" inside "CYP1A2*1F", not "*1FA"."""
    left = r"(?<![A-Za-z0-9])" if name[:1].isalnum() else ""
    return re.compile(rf"{left}{re.escape(name)}(?![A-Za-z0-9])")


def aliased_letters(quote: str, aliases: dict[str, Allele]) -> set[str]:
    """The letters whose curator-declared names ("*1F") the quote uses."""
    return {letter for name, letter in aliases.items() if _token(name).search(quote)}


def homozygous_letters(quote: str) -> set[str]:
    """The letters of the homozygous genotypes the quote names as the group
    with the effect ("A/A genotype", "AA homozygotes"); a heterozygous "C/A"
    names none, and neither does a reference group ("compared with the AA
    genotype")."""
    return {letter for letter in ALLELES if _homozygous_named(quote, letter)}


def named_letters(quote: str) -> set[str]:
    """The letters the quote names in allele notation ("C allele", "-163A",
    "G>A"), homozygous genotypes aside."""
    return {
        letter
        for letter in ALLELES
        if any(pattern.search(quote) for pattern in _allele_patterns(letter))
    }


def _homozygous_named(quote: str, letter: str) -> bool:
    for pattern in _homozygous_patterns(letter):
        for match in pattern.finditer(quote):
            if not COMPARISON.search(quote[max(0, match.start() - 30) : match.start()]):
                return True
    return False


def quote_names(
    quote: str,
    rsid: str,
    allele: str,
    resolved: dict[str, ResolvedMarker],
    aliases: dict[str, Allele] | None = None,
) -> str | None:
    """The letter the quote ties to an effect for the marker: the allele itself,
    else its complement (a reverse-strand report), else None.

    The quote must name the marker (rsID or gene) and the letter in effect
    notation: "A allele", "allele A", "-13910T", "A carriers", "carriers of A",
    the changed (right-hand) side of "G>A", a homozygous genotype ("A/A
    genotype") or a curator-declared allele name (``aliases``, "*1F"). A
    heterozygous genotype ("AG genotype") or the left-hand side of a
    substitution names no effect allele."""
    if not names_marker(quote, rsid, resolved):
        return None
    if allele in aliased_letters(quote, aliases or {}):
        return allele
    named = named_letters(quote)
    for letter in (allele, COMPLEMENT[allele]):
        if letter in named:
            return letter
    # A homozygous genotype names the allele only when no other letter is the
    # one the quote ties to the effect ("compared with AA, C carriers ...").
    for letter in (allele, COMPLEMENT[allele]):
        if _homozygous_named(quote, letter) and not named - {letter}:
            return letter
    return None


def _homozygous_patterns(letter: str) -> list[re.Pattern[str]]:
    pair = rf"(?<![A-Za-z0-9*]){letter}/?{letter}(?![A-Za-z0-9])"
    return [
        # "A/A genotype", "AA homozygotes", "carriers of the A/A genotype"
        re.compile(rf"{pair}[- ]?(?:genotypes?|homozygotes?|homozygous)\b"),
        re.compile(rf"\bhomozygous (?:for )?(?:the )?{pair}"),  # "homozygous A/A"
    ]


def _allele_patterns(letter: str) -> list[re.Pattern[str]]:
    arrow = r"(?:>|->|→|\bto\b)"
    alone = r"(?![A-Za-z0-9])"
    # Not inside a name: the "A" of "CYP1A2*1A allele" is a star allele, not a
    # base; "-13910T allele" is read by the position pattern below.
    free = r"(?<![A-Za-z0-9*])"
    return [
        re.compile(rf"{free}{letter}[- ]?alleles?\b"),  # "A allele", "T-allele"
        re.compile(rf"\balleles? {letter}{alone}"),  # "allele A"
        re.compile(rf"(?<![A-Za-z])[ACGT]\s*{arrow}\s*{letter}{alone}"),  # G>A: A only
        # "-13910T", not "Fig. 2A", and not the left side of "13910C>T"
        re.compile(rf"\d{{3,}}\*?{letter}{alone}(?!\s*(?:>|->|→|/))"),
        re.compile(rf"{free}{letter}[- ]?carriers?\b"),  # "A carriers"
        re.compile(rf"\bcarriers? of (?:the )?{letter}{alone}"),  # "carriers of A"
    ]


def _clean(value: object) -> str:
    return " ".join(str(value).split()) if isinstance(value, str) else ""
