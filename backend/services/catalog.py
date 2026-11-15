"""Two catalog folders, loaded once; only approved, unedited entries get in.

This module also projects entries into the public API shapes and derives the
rsID catalog and the search index from the approved entries.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from backend.models.api import (
    CatalogName,
    GenotypeMeaningView,
    OutcomeContent,
    RsidCatalogItem,
    RsidDetail,
    RsidTraitLink,
    SearchResponse,
    SearchResult,
    SectionView,
    TraitCatalogDetail,
    TraitCatalogSummary,
    TraitMarker,
    TraitSource,
)
from backend.models.common import EvidenceLevel, TraitCategory
from backend.models.trait import Marker, TraitEntry, evidence_note, is_approved
from backend.models.trait import Section as EntrySection

ROOT = Path(__file__).resolve().parents[2]
CATALOG_ROOT = ROOT / "data" / "catalog"
CATALOG_NAMES: tuple[CatalogName, ...] = get_args(CatalogName)
EVIDENCE_RANK = {"limited": 1, "moderate": 2, "strong": 3}

logger = logging.getLogger(__name__)


@dataclass
class Catalog:
    name: CatalogName
    traits: dict[str, TraitEntry] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)  # file name -> reason


def read_entry(path: Path) -> TraitEntry:
    return TraitEntry.model_validate(json.loads(path.read_text(encoding="utf-8-sig")))


def load_catalog(name: CatalogName, root: Path = CATALOG_ROOT) -> Catalog:
    """Read ``<root>/<name>/<trait_id>.json``; drafts, edited files and entries
    whose provenance method names the other catalog are skipped."""
    catalog = Catalog(name)
    folder = root / name
    if not folder.is_dir():
        return catalog
    for path in sorted(folder.glob("*.json")):
        try:
            entry = read_entry(path)
        except (ValueError, ValidationError) as error:
            catalog.skipped[path.name] = f"invalid entry: {error}"
            continue
        if path.stem != entry.id:
            catalog.skipped[path.name] = f"file name must be {entry.id}.json"
        elif entry.provenance.method != name:
            # An approved entry copied into the other folder by hand must not be
            # served as that catalog's own entry.
            catalog.skipped[path.name] = (
                f"provenance method {entry.provenance.method} in {name} catalog"
            )
        elif not is_approved(entry):
            catalog.skipped[path.name] = "not approved, or edited since approval"
        else:
            catalog.traits[entry.id] = entry
    for file_name, reason in catalog.skipped.items():
        logger.warning("%s catalog: skipped %s (%s)", name, file_name, reason)
    return catalog


def load_catalogs(root: Path = CATALOG_ROOT) -> dict[CatalogName, Catalog]:
    return {name: load_catalog(name, root) for name in CATALOG_NAMES}


# --- projections ---------------------------------------------------------------


def _sections(sections: Sequence[EntrySection]) -> list[SectionView]:
    return [SectionView(title=item.title, body=item.body) for item in sections]


def _meanings(marker: Marker) -> list[GenotypeMeaningView]:
    return [
        GenotypeMeaningView(genotype=m.genotype, meaning=m.meaning, effect=m.effect)
        for m in marker.genotype_meanings
    ]


def _marker(entry: TraitEntry, marker: Marker) -> TraitMarker:
    return TraitMarker(
        rsid=marker.rsid,
        gene=marker.gene,
        description=marker.summary,
        role="primary" if marker is entry.primary_marker else "context",
        alleles=list(marker.alleles),
        genotype_meanings=_meanings(marker),
    )


def search_terms(entry: TraitEntry) -> list[str]:
    """Extra words the catalog page filter can match: id, keywords, markers, genes.

    Outcome labels ("Likely") are deliberately absent; they would match every
    decision-table trait."""
    terms = [entry.id, *entry.keywords]
    for marker in entry.markers:
        terms.extend([marker.rsid, marker.gene])
    return list(dict.fromkeys(term for term in terms if term))


def trait_summary(entry: TraitEntry) -> TraitCatalogSummary:
    return TraitCatalogSummary(
        id=entry.id,
        name=entry.name,
        category=entry.category,
        description=entry.texts.description,
        simple_summary=entry.texts.simple_summary,
        technical_summary=entry.texts.technical_summary,
        evidence_level=entry.evidence_level,
        evidence_note=evidence_note(entry),
        keywords=list(entry.keywords),
        search_terms=search_terms(entry),
        strategy=entry.interpretation.strategy,
        marker_count=len(entry.markers),
    )


def trait_detail(entry: TraitEntry) -> TraitCatalogDetail:
    texts = entry.texts
    return TraitCatalogDetail(
        id=entry.id,
        name=entry.name,
        category=entry.category,
        description=texts.description,
        simple_summary=texts.simple_summary,
        technical_summary=texts.technical_summary,
        model_limit_summary=texts.model_limit_summary,
        evidence_level=entry.evidence_level,
        evidence_note=evidence_note(entry),
        keywords=list(entry.keywords),
        sources=[
            TraitSource(name=s.name, url=s.url, reference=s.reference, notes=s.notes)
            for s in entry.evidence.sources
        ],
        simple_explanation=_sections(list(texts.layers.simple)),
        genetic_explanation=_sections(list(texts.layers.genetic)),
        technical_explanation=_sections(list(texts.layers.technical)),
        practical_takeaway=_sections(list(texts.practical_takeaway)),
        research_spotlight=_sections(list(texts.research_spotlight)),
        limitations=list(entry.limitations),
        strategy=entry.interpretation.strategy,
        markers=[_marker(entry, marker) for marker in entry.markers],
        outcomes={
            key: OutcomeContent(**outcome.model_dump(exclude={"finding_ids"}))
            for key, outcome in entry.interpretation.outcomes.items()
        },
    )


# --- rsID catalog, derived from approved entries --------------------------------


def _uses(catalog: Catalog, rsid: str) -> list[tuple[TraitEntry, Marker]]:
    return [
        (entry, marker)
        for entry in catalog.traits.values()
        for marker in entry.markers
        if marker.rsid == rsid.lower()
    ]


def _strongest(levels: list[EvidenceLevel]) -> EvidenceLevel | None:
    best: EvidenceLevel | None = None
    for level in levels:
        if best is None or EVIDENCE_RANK[level] > EVIDENCE_RANK[best]:
            best = level
    return best


def _gene(uses: list[tuple[TraitEntry, Marker]]) -> str | None:
    genes = list(dict.fromkeys(marker.gene for _, marker in uses))
    return genes[0] if len(genes) == 1 else None


def _plain_summary(uses: list[tuple[TraitEntry, Marker]]) -> str:
    summaries = list(dict.fromkeys(marker.summary for _, marker in uses))
    return " ".join(summaries)


def _link(entry: TraitEntry, marker: Marker) -> RsidTraitLink:
    return RsidTraitLink(
        trait_id=entry.id,
        trait_name=entry.name,
        category=entry.category,
        description=marker.summary,
        role="primary" if marker is entry.primary_marker else "context",
        evidence_level=entry.evidence_level,
        genotype_meanings=_meanings(marker),
    )


def rsid_items(catalog: Catalog) -> list[RsidCatalogItem]:
    rsids = sorted({m.rsid for entry in catalog.traits.values() for m in entry.markers})
    items = []
    for rsid in rsids:
        uses = _uses(catalog, rsid)
        items.append(
            RsidCatalogItem(
                rsid=rsid,
                gene=_gene(uses),
                plain_english_summary=_plain_summary(uses),
                trait_count=len({entry.id for entry, _ in uses}),
                evidence_level=_strongest([entry.evidence_level for entry, _ in uses]),
            )
        )
    return items


def rsid_detail(catalog: Catalog, rsid: str) -> RsidDetail | None:
    uses = _uses(catalog, rsid)
    if not uses:
        return None
    rsid = uses[0][1].rsid
    links = [_link(entry, marker) for entry, marker in uses]
    meanings: list[GenotypeMeaningView] = []
    for _, marker in uses:
        for meaning in _meanings(marker):
            if meaning not in meanings:
                meanings.append(meaning)
    sources: list[TraitSource] = []
    seen_urls: set[str] = set()
    for entry, marker in uses:
        cited = {
            f.source_id for f in entry.evidence.findings if f.id in marker.finding_ids
        }
        for source in entry.evidence.sources:
            if source.id in cited and source.url not in seen_urls:
                seen_urls.add(source.url)
                sources.append(
                    TraitSource(
                        name=source.name,
                        url=source.url,
                        reference=source.reference,
                        notes=source.notes,
                    )
                )
    placements = sorted(
        {
            f"{p.genome_build} chr{p.chromosome}:{p.position}"
            for _, marker in uses
            for p in marker.placements
        }
    )
    alleles = "/".join(uses[0][1].alleles)
    trait_names = ", ".join(dict.fromkeys(link.trait_name for link in links))
    gene = _gene(uses)
    technical = (
        f"{rsid} ({gene or 'several genes'}) carries the forward alleles {alleles} "
        f"and is placed at {'; '.join(placements)}. "
        f"It is used by {len(links)} trait{'s' if len(links) != 1 else ''} "
        f"in this catalog, with {len(meanings)} distinct genotype meanings."
    )
    roles = ", ".join(
        f"{link.trait_name} ("
        + ("decides the outcome" if link.role == "primary" else "context only")
        + ")"
        for link in links
    )
    return RsidDetail(
        rsid=rsid,
        gene=gene,
        plain_english_summary=_plain_summary(uses),
        technical_summary=technical,
        description=(
            f"{rsid} is used by {len(links)} trait"
            f"{'s' if len(links) != 1 else ''} in this catalog: {trait_names}. "
            "Each trait reviews its own wording for every genotype."
        ),
        genotype_meanings=meanings,
        effect_directions=list(dict.fromkeys(m.effect for m in meanings)),
        traits=links,
        story_sections=[
            SectionView(
                title="Why this marker is here",
                body=f"{rsid} appears because {trait_names} "
                f"{'cites' if len(links) == 1 else 'cite'} it in the included "
                "research. A single marker never explains a whole trait; the "
                "wording for each genotype is reviewed per trait.",
            ),
            SectionView(
                title="Where the evidence comes from",
                body="Sources cited for this marker: "
                + (", ".join(source.name for source in sources) or "none listed")
                + ".",
            ),
        ],
        interpretation_notes=[
            SectionView(
                title="How it enters a trait result",
                body=f"Role per trait: {roles}. A primary marker's genotype is looked "
                "up in that trait's decision table; a context marker is only reported "
                "as agreeing or disagreeing.",
            ),
            SectionView(
                title="What is not computed",
                body="No score, weight, odds ratio or probability is attached to a "
                "genotype. Every meaning is an association reported in the included "
                "research, not a certainty.",
            ),
        ],
        sources=sources,
    )


# --- search --------------------------------------------------------------------


def _matches(query: str, values: list[str | None]) -> bool:
    tokens = query.lower().split()
    haystack = " ".join(value for value in values if value).lower()
    return all(token in haystack for token in tokens)


def search(
    catalog: Catalog,
    query: str,
    category: TraitCategory | None = None,
    evidence_level: EvidenceLevel | None = None,
    limit: int = 8,
) -> SearchResponse:
    results: list[SearchResult] = []
    if not query.strip():
        return SearchResponse(query=query, results=results)
    for entry in catalog.traits.values():
        if category and entry.category != category:
            continue
        if evidence_level and entry.evidence_level != evidence_level:
            continue
        values: list[str | None] = [
            entry.name,
            entry.category,
            entry.texts.description,
            entry.texts.simple_summary,
            entry.texts.technical_summary,
            *search_terms(entry),
            *(marker.summary for marker in entry.markers),
        ]
        if _matches(query, values):
            results.append(
                SearchResult(
                    kind="trait",
                    title=entry.name,
                    subtitle=entry.category,
                    description=entry.texts.simple_summary,
                    url=f"/traits/{entry.id}",
                )
            )
    for item in rsid_items(catalog):
        uses = _uses(catalog, item.rsid)
        if category and not any(entry.category == category for entry, _ in uses):
            continue
        if evidence_level and item.evidence_level != evidence_level:
            continue
        values = [
            item.rsid,
            item.gene,
            item.plain_english_summary,
            *(entry.name for entry, _ in uses),
            *(m.effect for _, marker in uses for m in marker.genotype_meanings),
        ]
        if _matches(query, values):
            results.append(
                SearchResult(
                    kind="rsid",
                    title=item.rsid,
                    subtitle=item.gene or "genetic marker",
                    description=item.plain_english_summary,
                    url=f"/rsids/{item.rsid}",
                )
            )
    return SearchResponse(query=query, results=results[:limit])
