"""Shared types of the research pipeline.

The drafters (model or template) only produce ``DraftContent``: the texts, the
genotype meanings and the decision table. Markers, placements, alleles, sources
and findings always come from the deterministic steps and are merged in by
``assemble.assemble_entry``."""

from collections.abc import Callable
from typing import Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from backend.models.common import EvidenceLevel, TraitCategory
from backend.models.trait import Allele, Placement, Rsid, Text, Tone

Fetch = Callable[[str], tuple[int, bytes]]
"""GET one URL and return the status and the body; tests pass a fake."""


class ResearchModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Inheritance = Literal["dominant", "recessive", "unclear"]
MAX_LABEL_CHARS = 24


class Result(ResearchModel):
    """The curator's short result for one genotype ("Fast") and, optionally,
    its headline ("You probably break down caffeine quickly")."""

    label: str = Field(min_length=1, max_length=MAX_LABEL_CHARS)
    headline: Text | None = None

    @field_validator("label", "headline")
    @classmethod
    def _no_digits(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if any(char.isdigit() for char in value):
            raise ValueError("a result and its headline have no digits")
        return value


class Results(ResearchModel):
    """One result per count of the allele that counts."""

    no_copies: Result
    one_copy: Result
    two_copies: Result

    @model_validator(mode="after")
    def _two_sides(self) -> "Results":
        if _same(self.no_copies.label, self.two_copies.label):
            raise ValueError(
                "no copies and two copies have the same result; the allele "
                "would change nothing"
            )
        return self

    def by_key(self) -> dict[str, Result]:
        return {
            "no_copies": self.no_copies,
            "one_copy": self.one_copy,
            "two_copies": self.two_copies,
        }

    @property
    def reading(self) -> Inheritance:
        """What one copy means, from the results: like two copies (dominant),
        like none (recessive) or neither (unclear)."""
        if _same(self.one_copy.label, self.two_copies.label):
            return "dominant"
        if _same(self.one_copy.label, self.no_copies.label):
            return "recessive"
        return "unclear"


def _same(first: str, second: str) -> bool:
    return first.casefold() == second.casefold()


class Effect(ResearchModel):
    """The curator's statement of what the trait reads: the allele whose copies
    count, a short result per genotype, and optionally the paper it is taken
    from (without one the run picks a paper).

    ``allele`` is on the forward strand (as RefSNP lists the alleles).
    ``means`` and ``inheritance`` are the older form of the statement; they
    stay optional so saved run inputs still load, and drafting no longer
    reads them: it needs ``results``."""

    rsid: Rsid
    allele: Allele
    results: Results | None = None
    means: Text | None = None
    inheritance: Inheritance | None = None
    pmid: str | None = Field(default=None, pattern=r"^\d+$")


class Seed(ResearchModel):
    """What a human knows before the pipeline runs: names, markers, must-read
    papers and, optionally, the effect the entry reads (``effect``)."""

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
    # Curator-declared: the allele that decides and a short result per
    # genotype. Without it
    # the entry is educational.
    effect: Effect | None = None
    notes: Text | None = None

    @property
    def marker_rsids(self) -> list[str]:
        """The markers a run resolves: the seed's, then the declared effect's.
        Derived, not stored, so a saved seed or run input never changes when
        it is read again."""
        extra = [self.effect.rsid] if self.effect is not None else []
        return list(dict.fromkeys([*self.rsids, *extra]))

    @property
    def paper_pmids(self) -> list[str]:
        """The papers a run always fetches: the seed's, then the effect's."""
        extra = [self.effect.pmid] if self.effect and self.effect.pmid else []
        return list(dict.fromkeys([*self.pmids, *extra]))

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
    cited: int = 0  # Europe PMC's citedByCount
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
    # GWAS Catalog trait labels found by a loose search (discovery runs only).
    gwas_labels: list[str] = Field(default_factory=list)
    # Every genome-wide row of the deciding marker, whatever its trait, and
    # whether that lookup failed (the evidence level then rests on papers).
    marker_associations: list[GwasAssociation] = Field(default_factory=list)
    marker_gwas_failed: bool = False


class SuggestionEvidence(ResearchModel):
    """One sentence a suggestion rests on, and the paper it is from."""

    sentence: Text
    source_id: str
    title: str = ""
    pmid: str | None = None


SuggestionKind = Literal[
    "marker", "paper", "gwas_term", "phenotype_term", "allele_alias", "effect"
]


class Suggestion(ResearchModel):
    """A seed entry the run proposes; nothing is applied until a curator
    accepts it. ``letter`` is pre-filled for an allele name only when exactly
    one letter is stated for it in the papers.

    An "effect" suggestion is a supporting finding that names an allele:
    ``rsid`` and ``letter`` are its marker and allele, ``pmid`` its paper. The
    curator adds ``results`` before it becomes the seed's ``effect``.
    ``means`` and ``inheritance`` are kept only so old run records load."""

    kind: SuggestionKind
    value: Text
    rsid: Rsid | None = None
    letter: Allele | None = None
    pmid: str | None = Field(default=None, pattern=r"^\d+$")
    results: Results | None = None
    means: Text | None = None
    inheritance: Inheritance | None = None
    papers: int = 0
    question: str | None = None
    note: str | None = None
    evidence: list[SuggestionEvidence] = Field(default_factory=list)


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


class SectionProse(ResearchModel):
    title: Text
    body: Text


class OutcomeProse(ResearchModel):
    """The words of one result: why (tooltip), what it means (summary) and,
    when the curator left it blank, the headline. Its key, tone, label, card
    tooltip and citations are the code's."""

    headline: Text | None = None
    headline_tooltip: Text
    outcome_summary: Text


class DraftProse(ResearchModel):
    """What the model drafter writes, in the order of the result page (the
    reader's own result first, then the trait): the schema the model sees
    (``curation/prompts/draft-entry.schema.json``); ``draft.prose_schema``
    adds the plan's outcome keys and rsIDs as required keys, and how many
    sections each layer has (``draft.SECTION_COUNTS``). No finding ids,
    keywords or limitations (the code's)."""

    outcomes: dict[str, OutcomeProse]
    description: Text
    simple_summary: Text
    technical_summary: Text
    simple: list[SectionProse] = Field(min_length=1)
    genetic: list[SectionProse] = Field(min_length=1)
    technical: list[SectionProse] = Field(min_length=1)
    practical_takeaway: list[SectionProse] = Field(min_length=1)
    research_spotlight: list[SectionProse] = Field(min_length=1)
    marker_summaries: dict[str, Text]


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
    # Ollama's timing: loading the model, reading the prompt, writing.
    load_seconds: float | None = None
    prompt_seconds: float | None = None
    write_seconds: float | None = None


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


class Background(ResearchModel):
    """Plain-language background for the drafting prompt (``background.py``):
    NCBI Gene summaries by gene symbol and the trait's everyday Wikipedia
    text. The prompt reads it; no finding cites it."""

    genes: dict[str, str] = Field(default_factory=dict)
    wiki_title: str = ""
    everyday: str = ""


class RunRecord(ResearchModel):
    """``run.json``: what happened, how long each step took, what went wrong."""

    run_id: str
    trait_id: str
    trait_name: str
    # The research run whose saved responses this run read: its own id for a
    # run that searched, the original research run's for a redraft (also a
    # redraft of a redraft). None in runs saved before 2026-11-19: their own.
    source_run: str | None = None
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
    # Stopped by the curator (``error`` then says so): no draft was written.
    cancelled: bool = False
    # Every request of the run was made: a redraft has its research to read.
    # False for a run that failed or was cancelled during the searches.
    researched: bool = False
    suggestions: list[Suggestion] = Field(default_factory=list)
    # The findings whose sentences went into the drafting prompt, in order.
    snippet_ids: list[str] = Field(default_factory=list)
    # The gene and everyday background that went into the drafting prompt.
    background: Background | None = None
    # The model draft's slot tally: slots kept and fallen back to a template,
    # sentences dropped by rule ("dropped_repeat": 2, ...); "dropped_dangling"
    # is the pipeline's gap (a sentence pointing at a dropped one), not a rule.
    tally: dict[str, int] = Field(default_factory=dict)
    # Automatic measures of the draft for the model comparison (metrics.py).
    metrics: dict[str, float | str] = Field(default_factory=dict)
