"""Shared types of the research pipeline.

The drafters (model or template) only produce ``DraftContent``: the texts, the
genotype meanings and the decision table. Markers, placements, alleles, sources
and findings always come from the deterministic steps and are merged in by
``assemble.assemble_entry``."""

from collections.abc import Callable
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from backend.models.common import EvidenceLevel, TraitCategory
from backend.models.trait import Allele, Placement, Rsid, Text, Tone

Fetch = Callable[[str], tuple[int, bytes]]
"""GET one URL and return the status and the body; tests pass a fake."""


class ResearchModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Seed(ResearchModel):
    """What a human knows before the pipeline runs: names, markers, must-read papers."""

    trait_id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: Text
    category: TraitCategory
    synonyms: list[Text] = Field(default_factory=list)
    keywords: list[Text] = Field(default_factory=list)
    rsids: list[Rsid] = Field(default_factory=list)
    pmids: list[str] = Field(default_factory=list)
    gwas_terms: list[Text] = Field(default_factory=list)
    # Curator-declared: further phrases that name the trait itself, in the
    # trait's own direction ("rapid metabolizer", "high inducibility").
    phenotype_terms: list[Text] = Field(default_factory=list)
    # Curator-declared: allele names a paper may use instead of a letter, per
    # marker, on the forward strand ({"rs762551": {"*1F": "A"}}).
    allele_aliases: dict[Rsid, dict[Text, Allele]] = Field(default_factory=dict)
    notes: Text | None = None

    @property
    def trait_terms(self) -> list[str]:
        """Synonyms and phenotype terms: every phrase besides the name that
        names the trait."""
        return [*self.synonyms, *self.phenotype_terms]


class ResolvedMarker(ResearchModel):
    """What RefSNP says about one rsID; the studied allele pair is chosen later."""

    rsid: Rsid
    gene: Text | None
    reference_allele: Allele
    alleles: list[Allele] = Field(min_length=2)  # reference first, then alternates
    placements: list[Placement] = Field(min_length=1)
    url: Text
    warnings: list[str] = Field(default_factory=list)


class SavedResponse(ResearchModel):
    """One API response kept byte for byte in the run folder."""

    id: Text
    url: Text
    reason: Text
    path: Text | None = None
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    status: int | None = None
    elapsed_seconds: float = Field(ge=0)
    error: str | None = None


class Document(ResearchModel):
    """A paper as Europe PMC returns it: abstract always, full text when open access."""

    id: Text  # "pmid-2562960"
    pmid: str | None = Field(default=None, pattern=r"^\d+$")
    pmcid: str | None = None
    doi: str | None = None
    title: Text
    authors: str = ""
    year: str | None = None
    journal: str | None = None
    volume: str | None = None
    pages: str | None = None
    abstract: str = ""  # plain text, HTML removed
    full_text: str | None = None  # plain text from JATS XML, open access only
    url: Text
    open_access: bool = False
    origin: Literal["seed", "gwas", "search"]
    response_ids: list[str] = Field(default_factory=list)


class GwasAssociation(ResearchModel):
    """One GWAS Catalog association row, reduced to what a finding needs."""

    association_id: str
    rsid: str | None
    effect_allele: str | None
    reported_trait: str
    efo_id: str | None = None
    efo_trait: str | None = None
    p_value: str | None = None
    beta: str | None = None
    odds_ratio: str | None = None
    study_accession: str | None = None
    pmid: str | None = None
    sample: str | None = None
    mapped_genes: list[str] = Field(default_factory=list)
    response_id: str


class Acquisition(ResearchModel):
    documents: list[Document] = Field(default_factory=list)
    associations: list[GwasAssociation] = Field(default_factory=list)
    responses: list[SavedResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DraftSection(ResearchModel):
    title: Text
    body: Text
    finding_ids: list[str] = Field(default_factory=list)


class DraftOutcome(ResearchModel):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    tone: Tone
    label: Text
    headline: Text
    headline_tooltip: Text
    card_tooltip: Text
    outcome_summary: Text
    finding_ids: list[str] = Field(default_factory=list)


class DraftMeaning(ResearchModel):
    rsid: Rsid
    genotype: str
    meaning: Text
    effect: Text
    outcome: str | None = None


class DraftRule(ResearchModel):
    genotype: str
    outcome: str


class DraftContent(ResearchModel):
    """Everything a drafter writes. Keys of ``marker_summaries`` are rsIDs."""

    description: Text
    simple_summary: Text
    technical_summary: Text
    model_limit_summary: Text
    simple: list[DraftSection] = Field(min_length=1)
    genetic: list[DraftSection] = Field(min_length=1)
    technical: list[DraftSection] = Field(min_length=1)
    practical_takeaway: list[DraftSection] = Field(min_length=1)
    research_spotlight: list[DraftSection] = Field(min_length=1)
    evidence_level: EvidenceLevel
    evidence_rationale: Text
    keywords: list[Text] = Field(min_length=1)
    marker_summaries: dict[str, Text]
    marker_finding_ids: dict[str, list[str]] = Field(default_factory=dict)
    genotype_meanings: list[DraftMeaning] = Field(min_length=1)
    strategy: Literal["decision_table", "educational"]
    primary_marker: str | None = None
    rules: list[DraftRule] = Field(default_factory=list)
    outcomes: list[DraftOutcome] = Field(min_length=1)
    limitations: list[Text] = Field(min_length=1)


class CheckResult(ResearchModel):
    name: str
    level: Literal["error", "warning"]
    message: str


class StepRecord(ResearchModel):
    name: str
    status: Literal["ok", "failed", "skipped"]
    seconds: float = Field(ge=0)
    detail: str | None = None


class LLMExchange(ResearchModel):
    """One model call: how long it took and what the server counted."""

    call: int
    elapsed_seconds: float = Field(ge=0)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    tokens_per_second: float | None = None
    finish_reason: str | None = None
    cached: bool = False


class LLMRecord(ResearchModel):
    base_url: str
    model: str
    prompt_version: str | None = None
    calls: int = 0
    exchanges: list[LLMExchange] = Field(default_factory=list)


class RunInputs(ResearchModel):
    """``inputs.json``: what a replay needs. The seed and limit the run used and
    every saved response (Europe PMC, GWAS Catalog, RefSNP) with its URL, file
    and SHA-256."""

    seed: Seed
    limit: int
    responses: list[SavedResponse] = Field(default_factory=list)


class RunRecord(ResearchModel):
    """``run.json``: what happened, how long each step took, what went wrong."""

    run_id: str
    trait_id: str
    trait_name: str
    started_at: AwareDatetime
    completed_at: AwareDatetime | None = None
    seconds: float = 0
    steps: list[StepRecord] = Field(default_factory=list)
    drafter: Literal["llm", "template"] | None = None
    llm: LLMRecord | None = None
    checks: list[CheckResult] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    draft_path: str | None = None
    error: str | None = None
