"""Findings and sources from the acquisition (Stage 2 acquisition subagent).

Contract used by ``run.py``::

    structured_findings(seed, acquisition, resolved) -> (sources, findings)
    llm_findings(seed, acquisition, resolved, sources, findings, *, llm,
                 prompts_dir) -> list[Finding]

- Sources: one ``dbsnp_<rsid>`` source per resolved marker and one per
  document (id ``pmid_<pmid>`` or the document id), with reference text built
  from authors, year, journal, DOI and PMID.
- Structured findings come from GWAS association rows (rsID, effect allele,
  reported trait, p-value, sample) with ``locator`` naming the association id;
  a finding for a marker that is not resolved is kept as ``context``.
- Model-assisted findings read abstracts and full text; every finding carries a
  verbatim ``quote`` that must be found in the document text, otherwise it is
  dropped with a warning. Finding ids continue the ``f<n>`` sequence."""

import re
from pathlib import Path
from typing import Any, cast

from backend.models.trait import Allele, Finding, Source, Support

from .checks import normalize_text
from .llm import LLMClient, LLMError, LLMUnavailable
from .types import Acquisition, Document, GwasAssociation, ResolvedMarker, Seed

MAX_DOCUMENT_CHARS = 12_000  # abstract plus full text shown to the model
MAX_MODEL_FINDINGS = 6  # per document
SUPPORTS = ("supports", "contradicts", "context")
ALLELES = ("A", "C", "G", "T")
GWAS_CATALOG = "https://www.ebi.ac.uk/gwas/"
FINDING_ID = re.compile(r"f(\d+)")


def structured_findings(
    seed: Seed, acquisition: Acquisition, resolved: dict[str, ResolvedMarker]
) -> tuple[list[Source], list[Finding]]:
    """Deterministic sources and findings: markers, GWAS rows, seed papers."""
    sources = [dbsnp_source(marker) for marker in resolved.values()]
    sources.extend(paper_source(document) for document in acquisition.documents)
    fetched = {document.pmid for document in acquisition.documents if document.pmid}
    studies: dict[str, Source] = {}
    for association in acquisition.associations:
        if association.pmid not in fetched:
            source = study_source(association)
            studies.setdefault(source.id, source)
    sources.extend(studies.values())

    findings: list[Finding] = []
    for marker in resolved.values():
        findings.append(marker_finding(f"f{len(findings) + 1}", marker))
    terms = [seed.name, *seed.synonyms, *seed.gwas_terms]
    for association in acquisition.associations:
        if association.rsid is None:
            continue
        supports = association.rsid in resolved and any(
            _overlap(term, trait)
            for term in terms
            for trait in (association.reported_trait, association.efo_trait)
            if trait
        )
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


def _overlap(term: str, trait: str) -> bool:
    """Case-insensitive containment either way: a seed name or synonym inside
    the catalog's trait label, or the label inside the name."""
    first, second = term.casefold(), trait.casefold()
    return first in second or second in first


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


# -- model findings ---------------------------------------------------------


def llm_findings(
    seed: Seed,
    acquisition: Acquisition,
    resolved: dict[str, ResolvedMarker],
    sources: list[Source],
    findings: list[Finding],
    *,
    llm: LLMClient,
    prompts_dir: Path,
) -> list[Finding]:
    """Findings the model reads out of each paper, kept only with a verbatim quote."""
    system = (prompts_dir / "findings.system.md").read_text(encoding="utf-8")
    template = (prompts_dir / "findings.user.md").read_text(encoding="utf-8")
    source_ids = {source.id for source in sources}
    next_id = next_finding_id(findings)
    found: list[Finding] = []
    for document in acquisition.documents:
        text = document_text(document)
        source_id = source_id_of(document)
        if not text or source_id not in source_ids:
            continue
        user = fill(
            template,
            {
                "trait_name": seed.name,
                "synonyms": ", ".join(seed.synonyms) or "none",
                "rsids": ", ".join(resolved) or "none",
                "document_label": document_label(document),
                "document_text": text,
            },
        )
        try:
            reply = llm.complete_json(system, user)
        except LLMUnavailable as error:
            acquisition.warnings.append(
                f"model findings stopped at {document.id}: {error}"
            )
            break
        except LLMError as error:
            acquisition.warnings.append(
                f"model findings skipped for {document.id}: {error}"
            )
            continue
        items = reply.get("findings")
        for item in (items if isinstance(items, list) else [])[:MAX_MODEL_FINDINGS]:
            finding = model_finding(
                item, f"f{next_id}", source_id, document, text, resolved, acquisition
            )
            if finding is not None:
                found.append(finding)
                next_id += 1
    return found


def next_finding_id(findings: list[Finding]) -> int:
    numbers = [int(m.group(1)) for f in findings if (m := FINDING_ID.fullmatch(f.id))]
    return max(numbers, default=0) + 1


def document_text(document: Document) -> str:
    """Abstract plus full text, capped, exactly as the model sees it."""
    parts = [part for part in (document.abstract, document.full_text) if part]
    return "\n\n".join(parts)[:MAX_DOCUMENT_CHARS]


def document_label(document: Document) -> str:
    details = [f"PMID {document.pmid}" if document.pmid else "", document.year or ""]
    inside = ", ".join(part for part in details if part)
    return f"{document.title} ({inside})" if inside else document.title


def fill(template: str, values: dict[str, str]) -> str:
    """Replace ``{{name}}`` placeholders; braces elsewhere are left alone."""
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    return template


def model_finding(
    item: Any,
    finding_id: str,
    source_id: str,
    document: Document,
    text: str,
    resolved: dict[str, ResolvedMarker],
    acquisition: Acquisition,
) -> Finding | None:
    """One reply item, validated; None (with a warning) when it cannot be trusted."""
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
    rsid, allele = _clean(item.get("rsid")).lower(), _clean(item.get("allele")).upper()
    support = _clean(item.get("support")).lower()
    in_abstract = normalize_text(quote) in normalize_text(document.abstract)
    locator = _clean(item.get("locator")) or (
        "Abstract" if in_abstract else "Full text"
    )
    return Finding(
        id=finding_id,
        source_id=source_id,
        statement=statement,
        locator=locator,
        support=cast(Support, support if support in SUPPORTS else "context"),
        rsid=rsid if rsid in resolved else None,
        allele=cast(Allele, allele) if allele in ALLELES else None,
        phenotype=_clean(item.get("phenotype")) or None,
        population=_clean(item.get("population")) or None,
        quote=quote,
    )


def _clean(value: object) -> str:
    return " ".join(str(value).split()) if isinstance(value, str) else ""
