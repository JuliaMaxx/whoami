"""Public response shapes. Field names follow the original React pages where the
meaning survived; replaced numbers (confidence, score, weight, odds ratio) became an
evidence note, a markers-found count and an outcome tone."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import EvidenceLevel, SearchResultKind, TraitCategory
from .trait import GenomeBuild, Tone

Strategy = Literal["decision_table", "educational"]
MarkerRole = Literal["primary", "context"]
MarkerStatus = Literal[
    "found",
    "missing",
    "no_call",
    "partial",
    "conflicting",
    "unsupported",
    "build_mismatch",
]
Agreement = Literal["agrees", "disagrees"]
CatalogName = Literal["manual", "pipeline"]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Section(ApiModel):
    title: str
    body: str


class TraitSource(ApiModel):
    name: str
    url: str
    reference: str
    notes: str


class GenotypeMeaning(ApiModel):
    genotype: str
    meaning: str
    effect: str


class OutcomeContent(ApiModel):
    tone: Tone
    label: str
    headline: str
    headline_tooltip: str
    card_tooltip: str
    outcome_summary: str


class TraitMarker(ApiModel):
    rsid: str
    gene: str
    description: str
    role: MarkerRole
    alleles: list[str]
    genotype_meanings: list[GenotypeMeaning]


class TraitCatalogSummary(ApiModel):
    id: str
    name: str
    category: TraitCategory
    description: str
    simple_summary: str
    technical_summary: str
    evidence_level: EvidenceLevel
    evidence_note: str
    keywords: list[str]
    search_terms: list[str] = Field(min_length=1)
    strategy: Strategy
    marker_count: int = Field(ge=1)


class TraitCatalogDetail(ApiModel):
    id: str
    name: str
    category: TraitCategory
    description: str
    simple_summary: str
    technical_summary: str
    model_limit_summary: str
    evidence_level: EvidenceLevel
    evidence_note: str
    keywords: list[str]
    sources: list[TraitSource]
    simple_explanation: list[Section]
    genetic_explanation: list[Section]
    technical_explanation: list[Section]
    practical_takeaway: list[Section]
    research_spotlight: list[Section]
    limitations: list[str]
    strategy: Strategy
    markers: list[TraitMarker] = Field(min_length=1)
    outcomes: dict[str, OutcomeContent]


class MarkerStatusItem(ApiModel):
    rsid: str
    status: MarkerStatus


class MarkerAnalysis(ApiModel):
    rsid: str
    gene: str
    role: MarkerRole
    status: MarkerStatus
    status_explanation: str
    genotype: str | None
    genome_build: GenomeBuild | None
    meaning: str | None
    effect: str | None
    agreement: Agreement | None


class UploadSummary(ApiModel):
    provider: str
    provider_label: str
    rows_read: int = Field(ge=0)
    diagnostics: list[str]


class TraitAnalysisMetrics(ApiModel):
    outcome: str
    tone: Tone
    result_content: OutcomeContent
    unavailable_reason: str | None
    markers: list[MarkerAnalysis] = Field(min_length=1)
    markers_found: int = Field(ge=0)
    markers_total: int = Field(ge=1)
    evidence_note: str
    result_explanation: list[Section]
    upload: UploadSummary


class TraitAnalysisSummary(ApiModel):
    trait_id: str
    name: str
    category: TraitCategory
    description: str
    evidence_level: EvidenceLevel
    evidence_note: str
    outcome: str
    tone: Tone
    outcome_label: str
    result_badge_tooltip: str
    marker_statuses: list[MarkerStatusItem] = Field(min_length=1)
    markers_found: int = Field(ge=0)
    markers_total: int = Field(ge=1)


class AnalysisResponse(ApiModel):
    """Every catalog trait evaluated against one upload, plus how it was read."""

    upload: UploadSummary
    traits: list[TraitAnalysisSummary]


class TraitAnalysisDetail(ApiModel):
    trait: TraitCatalogDetail
    analysis: TraitAnalysisMetrics


class RsidCatalogItem(ApiModel):
    rsid: str
    gene: str | None
    plain_english_summary: str
    trait_count: int = Field(ge=1)
    evidence_level: EvidenceLevel | None


class RsidTraitLink(ApiModel):
    trait_id: str
    trait_name: str
    category: TraitCategory
    description: str
    role: MarkerRole
    evidence_level: EvidenceLevel
    genotype_meanings: list[GenotypeMeaning]


class RsidDetail(ApiModel):
    rsid: str
    gene: str | None
    plain_english_summary: str
    technical_summary: str
    description: str
    genotype_meanings: list[GenotypeMeaning]
    effect_directions: list[str]
    traits: list[RsidTraitLink]
    story_sections: list[Section]
    interpretation_notes: list[Section]
    sources: list[TraitSource]


class SearchResult(ApiModel):
    kind: SearchResultKind
    title: str
    subtitle: str
    description: str
    url: str


class SearchResponse(ApiModel):
    query: str
    results: list[SearchResult]


class UploadError(ApiModel):
    detail: str
