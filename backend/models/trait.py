"""One trait entry: every piece of shown text, its markers, evidence and approval.

The same schema serves the hand-written and the pipeline catalog. Approval is a
SHA-256 over every block except ``review``; an edited approved file no longer
matches its hash and is therefore a draft again.

``citations`` links a field to the evidence behind it: a field path (see
``field_paths``) -> ids of whole sources or of findings (a place in a source).
"""

import hashlib
import json
from collections.abc import Iterator, Sequence
from datetime import datetime, timezone
from itertools import combinations_with_replacement
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from .common import EvidenceLevel, TraitCategory

Text = Annotated[str, Field(min_length=1)]
Allele = Literal["A", "C", "G", "T"]
Rsid = Annotated[str, Field(pattern=r"^rs\d+$")]
Tone = Literal["likely", "less_likely", "uncertain"]
Support = Literal["supports", "contradicts", "context"]
GenomeBuild = Literal["GRCh37", "GRCh38"]
Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]

UNAVAILABLE = "unavailable"
EDUCATIONAL = "educational"


def normalize_genotype(value: str) -> str:
    """Two SNV alleles in a fixed order: AG and GA are the same unphased call."""
    letters = value.strip().upper()
    if len(letters) != 2 or any(letter not in "ACGT" for letter in letters):
        raise ValueError("a genotype must be exactly two of A, C, G and T")
    return "".join(sorted(letters))


def all_genotypes(alleles: Sequence[str]) -> set[str]:
    """The three unphased diploid genotypes of two alleles."""
    return {"".join(pair) for pair in combinations_with_replacement(sorted(alleles), 2)}


class TraitModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Section(TraitModel):
    """A titled paragraph; pipeline drafts must cite the findings behind it."""

    title: Text
    body: Text
    finding_ids: list[Text] = Field(default_factory=list)


class Layers(TraitModel):
    simple: list[Section] = Field(min_length=1)
    genetic: list[Section] = Field(min_length=1)
    technical: list[Section] = Field(min_length=1)


class Texts(TraitModel):
    description: Text
    simple_summary: Text
    technical_summary: Text
    model_limit_summary: Text
    layers: Layers
    practical_takeaway: list[Section] = Field(min_length=1)
    research_spotlight: list[Section] = Field(min_length=1)


class Placement(TraitModel):
    genome_build: GenomeBuild
    chromosome: str = Field(pattern=r"^(?:[1-9]|1[0-9]|2[0-2])$")
    position: int = Field(gt=0)


class GenotypeMeaning(TraitModel):
    genotype: str
    meaning: Text
    effect: Text
    # The trait outcome this genotype points to in the included research, if any.
    # Context markers use it to be reported as agreeing or disagreeing.
    outcome: Text | None = None

    @field_validator("genotype")
    @classmethod
    def normalize(cls, value: str) -> str:
        return normalize_genotype(value)


class Marker(TraitModel):
    rsid: Rsid
    gene: Text
    summary: Text
    alleles: list[Allele] = Field(min_length=2, max_length=2)
    placements: list[Placement] = Field(min_length=1)
    genotype_meanings: list[GenotypeMeaning] = Field(min_length=1)
    finding_ids: list[Text] = Field(min_length=1)

    @field_validator("rsid")
    @classmethod
    def lowercase(cls, value: str) -> str:
        return value.lower()

    @model_validator(mode="after")
    def complete_and_consistent(self) -> "Marker":
        if len(set(self.alleles)) != 2:
            raise ValueError(f"{self.rsid}: alleles must be two distinct letters")
        builds = [placement.genome_build for placement in self.placements]
        if len(set(builds)) != len(builds):
            raise ValueError(f"{self.rsid}: one placement per genome build")
        genotypes = [meaning.genotype for meaning in self.genotype_meanings]
        if sorted(genotypes) != sorted(all_genotypes(self.alleles)):
            raise ValueError(
                f"{self.rsid}: genotype meanings must cover exactly "
                f"{sorted(all_genotypes(self.alleles))}"
            )
        return self

    def placement(self, build: str) -> Placement | None:
        return next((p for p in self.placements if p.genome_build == build), None)

    def meaning(self, genotype: str) -> GenotypeMeaning:
        return next(m for m in self.genotype_meanings if m.genotype == genotype)


class Outcome(TraitModel):
    tone: Tone
    label: Text
    headline: Text
    headline_tooltip: Text
    card_tooltip: Text
    outcome_summary: Text
    finding_ids: list[Text] = Field(default_factory=list)


class Rule(TraitModel):
    genotype: str
    outcome: Text

    @field_validator("genotype")
    @classmethod
    def normalize(cls, value: str) -> str:
        return normalize_genotype(value)


class DecisionTable(TraitModel):
    """Genotype of the primary marker -> outcome key. Nothing is scored."""

    strategy: Literal["decision_table"]
    primary_marker: Rsid
    rules: list[Rule] = Field(min_length=1)
    outcomes: dict[str, Outcome]

    @field_validator("primary_marker")
    @classmethod
    def lowercase(cls, value: str) -> str:
        return value.lower()

    @model_validator(mode="after")
    def rules_resolve(self) -> "DecisionTable":
        genotypes = [rule.genotype for rule in self.rules]
        if len(set(genotypes)) != len(genotypes):
            raise ValueError("decision table rules overlap")
        if UNAVAILABLE not in self.outcomes:
            raise ValueError(f"decision table needs an {UNAVAILABLE!r} outcome")
        if self.outcomes[UNAVAILABLE].tone != "uncertain":
            raise ValueError(f"the {UNAVAILABLE!r} outcome must be uncertain")
        for rule in self.rules:
            if rule.outcome not in self.outcomes or rule.outcome == UNAVAILABLE:
                raise ValueError(f"rule {rule.genotype} -> unknown outcome")
        return self

    def outcome_for(self, genotype: str) -> str | None:
        return next((r.outcome for r in self.rules if r.genotype == genotype), None)


class Educational(TraitModel):
    """Shown and explained, but no personal outcome is derived from a genotype."""

    strategy: Literal["educational"]
    outcomes: dict[str, Outcome]

    @model_validator(mode="after")
    def has_educational_outcome(self) -> "Educational":
        if set(self.outcomes) != {EDUCATIONAL}:
            raise ValueError(
                f"educational entries have exactly one {EDUCATIONAL!r} outcome"
            )
        if self.outcomes[EDUCATIONAL].tone != "uncertain":
            raise ValueError(f"the {EDUCATIONAL!r} outcome must be uncertain")
        return self


Interpretation = Annotated[DecisionTable | Educational, Field(discriminator="strategy")]


class Source(TraitModel):
    id: Text
    name: Text
    url: str = Field(pattern=r"^https?://\S+$")
    reference: Text
    notes: Text
    doi: Text | None = None
    pmid: str | None = Field(default=None, pattern=r"^\d+$")


class Finding(TraitModel):
    """One reported result from one source, with where to find it."""

    id: Text
    source_id: Text
    statement: Text
    locator: Text
    support: Support
    rsid: Rsid | None = None
    allele: Allele | None = None
    phenotype: Text | None = None
    population: Text | None = None
    # A verbatim passage from the source; pipeline findings read from a paper
    # must carry one, so a curator can check the statement against the text.
    quote: Text | None = None

    @field_validator("rsid")
    @classmethod
    def lowercase(cls, value: str | None) -> str | None:
        return value.lower() if value else value


class Evidence(TraitModel):
    sources: list[Source] = Field(min_length=1)
    findings: list[Finding] = Field(min_length=1)

    @model_validator(mode="after")
    def references_resolve(self) -> "Evidence":
        source_ids = [source.id for source in self.sources]
        finding_ids = [finding.id for finding in self.findings]
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("source ids must be unique")
        if len(set(finding_ids)) != len(finding_ids):
            raise ValueError("finding ids must be unique")
        for finding in self.findings:
            if finding.source_id not in source_ids:
                raise ValueError(f"finding {finding.id}: unknown source")
        return self


class Provenance(TraitModel):
    method: Literal["manual", "pipeline"]
    run_id: Text | None = None
    generator: Text | None = None
    prompt_version: Text | None = None
    drafted_at: AwareDatetime | None = None
    notes: Text | None = None


class Review(TraitModel):
    status: Literal["draft", "approved"] = "draft"
    reviewer: Text | None = None
    approved_at: AwareDatetime | None = None
    approved_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def approval_is_complete(self) -> "Review":
        if self.status == "approved" and not (
            self.reviewer and self.approved_at and self.approved_sha256
        ):
            raise ValueError("approval needs a reviewer, a time and a content hash")
        return self


class TraitEntry(TraitModel):
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: Text
    category: TraitCategory
    keywords: list[Text] = Field(min_length=1)
    evidence_level: EvidenceLevel
    evidence_rationale: Text
    texts: Texts
    markers: list[Marker] = Field(min_length=1)
    interpretation: Interpretation
    evidence: Evidence
    limitations: list[Text] = Field(min_length=1)
    # Field path -> source or finding ids. Left out of the file's hash while
    # empty, so older files and their approvals stay valid.
    citations: dict[str, list[Text]] = Field(default_factory=dict)
    provenance: Provenance
    review: Review = Field(default_factory=Review)

    @model_validator(mode="after")
    def everything_resolves(self) -> "TraitEntry":
        rsids = [marker.rsid for marker in self.markers]
        if len(set(rsids)) != len(rsids):
            raise ValueError("each marker may appear once per trait")
        finding_ids = {finding.id for finding in self.evidence.findings}
        source_ids = {source.id for source in self.evidence.sources}
        # A link names a source or a finding by its id alone, so no id is both.
        shared = source_ids & finding_ids
        if shared:
            raise ValueError(f"ids used by a source and a finding: {sorted(shared)}")
        paths = set(field_paths(self))
        for path, ids in self.citations.items():
            if path not in paths:
                raise ValueError(f"citations: {path} is not a field of this entry")
            unknown = set(ids) - source_ids - finding_ids
            if unknown:
                raise ValueError(
                    f"citations: {path} links unknown ids {sorted(unknown)}"
                )
        for owner, ids in self.finding_citations():
            missing = set(ids) - finding_ids
            if missing:
                raise ValueError(f"{owner} cites unknown findings {sorted(missing)}")
        outcomes = self.interpretation.outcomes
        for marker in self.markers:
            for meaning in marker.genotype_meanings:
                if meaning.outcome is not None and meaning.outcome not in outcomes:
                    raise ValueError(
                        f"{marker.rsid} {meaning.genotype}: unknown outcome"
                    )
        if isinstance(self.interpretation, DecisionTable):
            primary = self.marker(self.interpretation.primary_marker)
            if primary is None:
                raise ValueError("the primary marker must be one of the trait markers")
            covered = {rule.genotype for rule in self.interpretation.rules}
            if covered != all_genotypes(primary.alleles):
                raise ValueError(
                    f"rules must cover every genotype of {primary.rsid}: "
                    f"{sorted(all_genotypes(primary.alleles))}"
                )
            for meaning in primary.genotype_meanings:
                expected = self.interpretation.outcome_for(meaning.genotype)
                if meaning.outcome not in (None, expected):
                    raise ValueError(
                        f"{primary.rsid} {meaning.genotype} disagrees with its rule"
                    )
        return self

    def marker(self, rsid: str) -> Marker | None:
        return next((m for m in self.markers if m.rsid == rsid.lower()), None)

    @property
    def primary_marker(self) -> Marker | None:
        if isinstance(self.interpretation, DecisionTable):
            return self.marker(self.interpretation.primary_marker)
        return None

    def sections(self) -> Iterator[tuple[str, Section]]:
        """Every titled paragraph with the slot it belongs to."""
        texts = self.texts
        groups = {
            "layers.simple": texts.layers.simple,
            "layers.genetic": texts.layers.genetic,
            "layers.technical": texts.layers.technical,
            "practical_takeaway": texts.practical_takeaway,
            "research_spotlight": texts.research_spotlight,
        }
        for slot, items in groups.items():
            for index, section in enumerate(items):
                yield f"{slot}[{index}]", section

    def finding_citations(self) -> Iterator[tuple[str, list[str]]]:
        """Every finding list (sections, markers, outcomes), for resolution and
        completeness checks; the ``citations`` block is checked on its own."""
        for slot, section in self.sections():
            yield slot, section.finding_ids
        for marker in self.markers:
            yield f"marker {marker.rsid}", marker.finding_ids
        for key, outcome in self.interpretation.outcomes.items():
            yield f"outcome {key}", outcome.finding_ids


SECTION_GROUPS = (
    "layers.simple",
    "layers.genetic",
    "layers.technical",
    "practical_takeaway",
    "research_spotlight",
)
OUTCOME_FIELDS = (
    "label",
    "headline",
    "headline_tooltip",
    "card_tooltip",
    "outcome_summary",
)


def sections_in(texts: Any, group: str) -> list[Any]:
    """The sections of one group ("layers.simple", "practical_takeaway", ...)."""
    if group.startswith("layers."):
        return list(getattr(texts.layers, group.removeprefix("layers.")))
    return list(getattr(texts, group))


def field_groups(entry: Any) -> Iterator[tuple[list[str], list[str]]]:
    """Every linkable field path, in groups, with the finding list that covers
    the whole group (a section's, a marker's or a result's ``finding_ids``;
    empty for fields outside such a group). Works on a ``TraitEntry`` and on a
    half-written manual draft, which has the same attribute names; a marker
    without an rsID has no paths yet.

    Paths: ``name``, ``keywords``, ``evidence_level``, ``evidence_rationale``,
    ``texts.description``, ``texts.layers.simple[0].body``,
    ``markers.rs123.alleles``, ``markers.rs123.placements.GRCh38``,
    ``markers.rs123.genotypes.AG.meaning``, ``outcomes.fast.headline``,
    ``rules.AG``, ``limitations[2]``."""
    yield ["name", "keywords", "evidence_level", "evidence_rationale"], []
    texts = entry.texts
    yield (
        [
            "texts.description",
            "texts.simple_summary",
            "texts.technical_summary",
            "texts.model_limit_summary",
        ],
        [],
    )
    for group in SECTION_GROUPS:
        for index, section in enumerate(sections_in(texts, group)):
            where = f"texts.{group}[{index}]"
            yield [f"{where}.title", f"{where}.body"], list(section.finding_ids)
    for marker in entry.markers:
        if not marker.rsid:
            continue
        where = f"markers.{marker.rsid.lower()}"
        paths = [
            f"{where}.rsid",
            f"{where}.gene",
            f"{where}.summary",
            f"{where}.alleles",
        ]
        paths += [f"{where}.placements.{p.genome_build}" for p in marker.placements]
        for meaning in marker.genotype_meanings:
            if meaning.genotype:
                genotype = f"{where}.genotypes.{meaning.genotype}"
                paths += [f"{genotype}.meaning", f"{genotype}.effect"]
        yield paths, list(marker.finding_ids)
    interpretation = entry.interpretation
    for key, outcome in interpretation.outcomes.items():
        yield (
            [f"outcomes.{key}.{name}" for name in OUTCOME_FIELDS],
            list(outcome.finding_ids),
        )
    rules = getattr(interpretation, "rules", None) or []
    yield [f"rules.{rule.genotype}" for rule in rules if rule.genotype], []
    yield [f"limitations[{index}]" for index in range(len(entry.limitations))], []


def field_paths(entry: Any) -> list[str]:
    return [path for paths, _ in field_groups(entry) for path in paths]


def linked_paths(entry: Any) -> tuple[list[str], list[str]]:
    """(linked, unlinked) field paths. A field is linked by the ``citations``
    block or by the finding list of its group (a section, a marker or a
    result: one row of chips in the editor)."""
    linked: list[str] = []
    unlinked: list[str] = []
    for paths, findings in field_groups(entry):
        for path in paths:
            if findings or entry.citations.get(path):
                linked.append(path)
            else:
                unlinked.append(path)
    return linked, unlinked


def entry_json(entry: BaseModel) -> dict[str, Any]:
    """The entry as written to a file: an empty ``citations`` block is left
    out, so files that link nothing look as they did before it existed."""
    data = entry.model_dump(mode="json")
    if not data.get("citations"):
        data.pop("citations", None)
    return data


def canonical_content(entry: BaseModel) -> bytes:
    """Everything except the review block, serialized the same way every time.

    Fields left at their default are omitted, so adding an optional field to
    the schema does not turn every approved entry into a draft."""
    content = entry.model_dump(mode="json", exclude={"review"}, exclude_defaults=True)
    return json.dumps(
        content, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


def content_sha256(entry: BaseModel) -> str:
    return hashlib.sha256(canonical_content(entry)).hexdigest()


def is_approved(entry: TraitEntry) -> bool:
    """Approved, and not edited since: the stored hash still matches the content."""
    review = entry.review
    return review.status == "approved" and review.approved_sha256 == content_sha256(
        entry
    )


def approve(entry: TraitEntry, reviewer: str, at: datetime | None = None) -> TraitEntry:
    """Return the entry with a review block that binds it to its current content."""
    review = Review(
        status="approved",
        reviewer=reviewer,
        approved_at=at or datetime.now(timezone.utc),
        approved_sha256=content_sha256(entry),
    )
    return entry.model_copy(update={"review": review})


def evidence_note(entry: TraitEntry) -> str:
    """How many included studies support or contradict the association."""
    sources: dict[str, set[str]] = {"supports": set(), "contradicts": set()}
    for finding in entry.evidence.findings:
        if finding.support in sources:
            sources[finding.support].add(finding.source_id)
    supporting, contradicting = len(sources["supports"]), len(sources["contradicts"])
    if not supporting and not contradicting:
        return "No included study reports a genotype association for this trait."
    note = f"Reported in {_count(supporting)} included {_studies(supporting)}."
    if contradicting:
        verb = "disagrees" if contradicting == 1 else "disagree"
        note += (
            f" {_count(contradicting).capitalize()} included "
            f"{_studies(contradicting)} {verb}."
        )
    return note


def _count(number: int) -> str:
    return {0: "no", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}.get(
        number, str(number)
    )


def _studies(number: int) -> str:
    return "study" if number == 1 else "studies"
