"""Public response shapes. Field names follow the original React pages where the
meaning survived; replaced numbers (confidence, score, weight, odds ratio) became an
evidence note, a markers-found count and an outcome tone."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from backend.services.research.types import RunRecord, Seed, Suggestion

from .common import EvidenceLevel, SearchResultKind, TraitCategory
from .draft import DraftEntry, MissingItem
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
    # A half-written manual draft: how many things are still missing.
    missing: int = Field(default=0, ge=0)
    # What a save or a delete must send as ``expected_sha256``: the content
    # hash, or for an invalid file the SHA-256 of its bytes.
    content_sha256: str | None = None
    rsids: list[str] = Field(default_factory=list)  # for the list's search
    # A draft whose content is exactly the approved entry of its catalog
    # (e.g. the approved run used again as a starting point); None when the
    # catalog has no approved entry of the trait, or for a catalog file.
    same_as_approved: bool | None = None


class Coverage(ApiModel):
    """How many of the entry's fields are linked to a source or a finding."""

    linked: int = Field(ge=0)
    total: int = Field(ge=0)


class EntryDetail(ApiModel):
    """One entry for the curator. ``entry`` and ``preview`` are there when it
    is complete; ``draft`` is the editable form of every manual entry, and
    ``missing`` lists what a half-written one still lacks."""

    summary: EntrySummary
    entry: TraitEntry | None
    draft: DraftEntry | None = None
    preview: TraitCatalogDetail | None
    checks: list[CheckItem]
    missing: list[MissingItem] = Field(default_factory=list)
    coverage: Coverage
    content_sha256: str
    # The first-pass copy of this manual draft exists: it is taken once.
    first_pass_taken: bool = False


Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class SaveEntryRequest(ApiModel):
    """Exactly one of ``entry`` (a complete entry) and ``draft`` (a manual
    entry in its editable form, which a manual draft may save half-written)."""

    entry: TraitEntry | None = None
    draft: DraftEntry | None = None
    # The content_sha256 of the file the curator opened; the save is refused
    # (409) when the file on disk has changed since. A file on disk that does
    # not parse has no hash; saving over it repairs it.
    expected_sha256: Sha256


class NewDraftRequest(ApiModel):
    """A new, empty manual draft."""

    trait_id: str = Field(pattern=r"^[a-z0-9_]+$", max_length=80)
    name: str = Field(min_length=1, max_length=200)
    category: TraitCategory
    # How many results the trait has (one per copy count at most): fixed
    # here, the editor offers no way to add or remove one later.
    results: int = Field(default=2, ge=2, le=3)


class FirstPassResponse(ApiModel):
    path: str


class PreviewRequest(ApiModel):
    """An entry as the editor holds it, saved or not: exactly one of a
    complete ``entry`` and a manual ``draft`` (which may be half-written)."""

    entry: TraitEntry | None = None
    draft: DraftEntry | None = None


class PreviewResult(ApiModel):
    """What a visitor with one genotype of the primary marker (or without the
    marker in their file: ``genotype`` None) sees."""

    key: str  # the genotype, "not_in_file" or "educational"
    genotype: str | None
    outcome: str
    label: str  # "CC → Wet"
    card: "TraitAnalysisSummary"
    page: "TraitAnalysisDetail"


class PreviewResponse(ApiModel):
    """The public pages of an entry. ``problem`` says why there are none yet
    (a half-written draft without markers, alleles, positions or rules)."""

    trait_detail: TraitCatalogDetail | None
    trait_summary: TraitCatalogSummary | None
    results: list[PreviewResult]
    # The rsID page of each marker, as it would be with the entry approved.
    rsid_pages: list[RsidDetail] = Field(default_factory=list)
    # The card of each marker in the rsID catalog, likewise.
    rsid_cards: list[RsidCatalogItem] = Field(default_factory=list)
    problem: str | None = None
    missing: list[MissingItem] = Field(default_factory=list)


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
    # A model id from ``curation/models.json``; None drafts with the default.
    model_id: str | None = None
    overwrite: bool = False
    limit: int = Field(default=20, ge=1, le=20)


class RedraftRequest(ApiModel):
    """Draft a saved run again with another model, from the same research."""

    model_id: str | None = None


class ModelInfo(ApiModel):
    """One model the curator can draft with, and whether it can be used now."""

    id: str
    label: str
    provider: str
    model: str
    notes: str
    default: bool
    available: bool
    problem: str | None = None  # why it is not available
    runs: int = 0  # model drafts so far
    median_seconds: float | None = None  # their median drafting time


# running: going on in this API; failed: an error, or stopped without one
# (killed, or still drafting from the command line); warnings: finished with
# warnings or check findings.
RunStatus = Literal["running", "ok", "warnings", "failed", "cancelled"]


class RunSummary(ApiModel):
    """One saved run of a trait, newest first in a list."""

    run_id: str
    trait_id: str
    started_at: AwareDatetime
    seconds: float
    drafter: str | None
    model: str | None  # the model the run called, if any
    sections: int  # sections in its draft (0 without a draft)
    template_slots: int  # slots that fell back to the template
    has_draft: bool
    # False while the model drafts, or when the run was killed then: its
    # research is saved, so a redraft resumes it.
    finished: bool = True
    # Every search of the run was made, so a redraft has its saved research.
    # False for a run cancelled or failed during the searches.
    researched: bool = True
    # The run is still going in this API (not stopped): it has no draft yet
    # and is not redrafted meanwhile.
    drafting: bool = False
    error: str | None = None
    # The draft's automatic measures (words, readability, speed, ...).
    metrics: dict[str, float | str] = Field(default_factory=dict)
    status: RunStatus = "ok"
    warning_count: int = 0  # the run's own warnings
    check_errors: int = 0  # the automatic checks of its draft
    check_warnings: int = 0
    # The seed the run used and how many papers it read per search (from
    # its inputs.json); None for a run saved without them.
    seed: Seed | None = None
    limit: int | None = None


class ActiveRunInfo(ApiModel):
    """A run going on in this API right now."""

    run_id: str
    kind: Literal["research", "redraft", "discover"]
    trait_id: str
    trait_name: str
    model: str | None
    started_at: AwareDatetime
    step: str | None  # the step it is in
    cancelling: bool  # cancelled, waiting for its next check point


class ResearchResponse(ApiModel):
    run: RunRecord
    draft: EntrySummary | None  # only when this run wrote the drafts folder file
    message: str | None = None  # e.g. the existing draft was kept


class DiscoverRequest(ApiModel):
    """A seed as the form holds it; discovery saves nothing."""

    seed: Seed
    limit: int = Field(default=20, ge=1, le=20)


class DiscoverResponse(ApiModel):
    run: RunRecord  # its ``suggestions`` are the proposals


class SaveSeedRequest(ApiModel):
    """The form's seed plus the suggestions the curator ticked."""

    seed: Seed
    accepted: list[Suggestion] = Field(default_factory=list)


class AlleleChoice(ApiModel):
    """One letter the curator may pick for a marker: the studied pair it
    gives, its genotypes with no, one and two copies of the letter (the form's
    labels) and the A/T or C/G warning."""

    allele: str
    pair: list[str]
    genotypes: list[str]
    warning: str | None = None


class RefSnpInfo(ApiModel):
    """What dbSNP says about one rsID, for the seed form."""

    rsid: str
    gene: str | None
    reference_allele: str
    alleles: list[str]  # reference first, then alternates by frequency
    choices: list[AlleleChoice]
    url: str
    warnings: list[str] = Field(default_factory=list)
