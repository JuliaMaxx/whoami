"""Public response shapes. Field names follow the original React pages where the
meaning survived; replaced numbers (confidence, score, weight, odds ratio) became an
evidence note, a markers-found count and an outcome tone."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from backend.services.research.types import RunRecord

from .common import EvidenceLevel, SearchResultKind, TraitCategory
from .trait import GenomeBuild, Tone, TraitEntry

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


class SectionView(ApiModel):
    title: str
    body: str


class TraitSource(ApiModel):
    name: str
    url: str
    reference: str
    notes: str


class GenotypeMeaningView(ApiModel):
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
    genotype_meanings: list[GenotypeMeaningView]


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
    simple_explanation: list[SectionView]
    genetic_explanation: list[SectionView]
    technical_explanation: list[SectionView]
    practical_takeaway: list[SectionView]
    research_spotlight: list[SectionView]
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
    lines_skipped: int = Field(ge=0)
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
    result_explanation: list[SectionView]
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
    genotype_meanings: list[GenotypeMeaningView]


class RsidDetail(ApiModel):
    rsid: str
    gene: str | None
    plain_english_summary: str
    technical_summary: str
    description: str
    genotype_meanings: list[GenotypeMeaningView]
    effect_directions: list[str]
    traits: list[RsidTraitLink]
    story_sections: list[SectionView]
    interpretation_notes: list[SectionView]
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


# --- curator routes (mounted only with WHOAMI_CURATOR=1) ------------------------

EntryLocation = Literal["drafts", "pipeline", "manual"]
# "invalid": the file does not parse as an entry; the summary carries the error.
EntryState = Literal["draft", "approved", "edited", "invalid"]
Reviewer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CheckItem(ApiModel):
    name: str
    level: Literal["error", "warning"]
    message: str


class CatalogStatus(ApiModel):
    name: CatalogName
    approved: int = Field(ge=0)
    skipped: dict[str, str]


class CuratorStatus(ApiModel):
    catalogs: list[CatalogStatus]
    drafts: int = Field(ge=0)
    llm_base_url: str
    llm_model: str


class EntrySummary(ApiModel):
    """One entry file as the curator sees it: where it is and whether it loads.

    An unreadable file is listed with state "invalid", its file name as the
    name and the parse error in ``error``; category and method are then None."""

    trait_id: str
    name: str
    category: TraitCategory | None
    location: EntryLocation
    state: EntryState  # "edited": approved once, changed since, so it no longer loads
    method: Literal["manual", "pipeline"] | None
    run_id: str | None
    drafted_at: AwareDatetime | None
    reviewer: str | None
    approved_at: AwareDatetime | None
    errors: int = Field(ge=0)
    warnings: int = Field(ge=0)
    modified_at: AwareDatetime
    error: str | None = None


class EntryDetail(ApiModel):
    summary: EntrySummary
    entry: TraitEntry
    preview: TraitCatalogDetail
    checks: list[CheckItem]
    content_sha256: str


Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class SaveEntryRequest(ApiModel):
    entry: TraitEntry
    # The content_sha256 of the file the curator opened; the save is refused
    # (409) when the file on disk has changed since. A file on disk that does
    # not parse has no hash; saving over it repairs it.
    expected_sha256: Sha256


class ApproveRequest(ApiModel):
    reviewer: Reviewer
    # The content_sha256 the curator reviewed; approval is refused (409) when
    # the file on disk no longer has it.
    expected_sha256: Sha256
    # None: the catalog the entry sits in, or the one its provenance names.
    catalog: CatalogName | None = None
    force: bool = False  # approve although the automatic checks report errors
    overwrite: bool = False  # replace an approved file of the same id in the catalog


class ApproveResponse(ApiModel):
    summary: EntrySummary
    path: str
    approved_sha256: str


class ResearchRequest(ApiModel):
    trait: str = Field(min_length=1, max_length=200)
    use_llm: bool = True
    overwrite: bool = False
    limit: int = Field(default=10, ge=1, le=20)


class ResearchResponse(ApiModel):
    run: RunRecord
    draft: EntrySummary | None  # only when this run wrote the drafts folder file
    message: str | None = None  # e.g. the existing draft was kept
