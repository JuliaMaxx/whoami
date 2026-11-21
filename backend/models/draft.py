"""A manual draft the curator is still writing: the entry's shape, nothing more.

``DraftEntry`` has the same fields as ``TraitEntry`` but none of its rules:
texts may be empty, lists may be short, alleles and positions may be missing.
A manual draft is saved in this form while it is half-written. What the
strict model still refuses is listed as readable "missing" items (``missing``)
and approval needs none left. ``previewable`` fills the missing text with
"Not written yet." so the curator can preview a draft before it is done.
"""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError
from pydantic_core import ErrorDetails

from .common import EvidenceLevel, TraitCategory
from .trait import (
    EDUCATIONAL,
    UNAVAILABLE,
    GenomeBuild,
    Provenance,
    Review,
    Support,
    Tone,
    TraitEntry,
    all_genotypes,
    field_paths,
)

PLACEHOLDER = "Not written yet."
PREVIEW_URL = "https://example.org/"  # a source without a link, in the preview only


class DraftModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _none_if_blank(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


# An optional value: an emptied text box means "not given".
Optional = Annotated[str | None, BeforeValidator(_none_if_blank)]


def _sorted_genotype(value: Any) -> Any:
    """ "ga" -> "AG", as the strict model normalizes it, so a link to
    ``rules.AG`` stays valid; anything else is left for the strict check."""
    if isinstance(value, str) and len(value.strip()) == 2:
        letters = value.strip().upper()
        if set(letters) <= set("ACGT"):
            return "".join(sorted(letters))
    return value


Genotype = Annotated[str, BeforeValidator(_sorted_genotype)]


def _stripped(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


# An rsID as a key: "rs671 " is "rs671", so the draft's field paths are the
# strict entry's.
Key = Annotated[str, BeforeValidator(_stripped)]


class DraftSection(DraftModel):
    title: str = ""
    body: str = ""
    finding_ids: list[str] = Field(default_factory=list)


class DraftLayers(DraftModel):
    simple: list[DraftSection] = Field(default_factory=list)
    genetic: list[DraftSection] = Field(default_factory=list)
    technical: list[DraftSection] = Field(default_factory=list)


class DraftTexts(DraftModel):
    description: str = ""
    simple_summary: str = ""
    technical_summary: str = ""
    model_limit_summary: str = ""
    layers: DraftLayers = Field(default_factory=DraftLayers)
    practical_takeaway: list[DraftSection] = Field(default_factory=list)
    research_spotlight: list[DraftSection] = Field(default_factory=list)


class DraftPlacement(DraftModel):
    genome_build: GenomeBuild
    chromosome: str = ""
    position: int | None = None


class DraftMeaning(DraftModel):
    genotype: Genotype
    meaning: str = ""
    effect: str = ""
    outcome: Optional = None


class DraftMarker(DraftModel):
    rsid: Key = ""
    gene: str = ""
    summary: str = ""
    alleles: list[str] = Field(default_factory=list)
    placements: list[DraftPlacement] = Field(default_factory=list)
    genotype_meanings: list[DraftMeaning] = Field(default_factory=list)
    finding_ids: list[str] = Field(default_factory=list)


class DraftOutcome(DraftModel):
    tone: Tone = "likely"
    label: str = ""
    headline: str = ""
    headline_tooltip: str = ""
    card_tooltip: str = ""
    outcome_summary: str = ""
    finding_ids: list[str] = Field(default_factory=list)


class DraftRule(DraftModel):
    genotype: Genotype
    outcome: str = ""


class DraftInterpretation(DraftModel):
    """Both strategies in one shape; an educational entry ignores the rules."""

    strategy: Literal["decision_table", "educational"] = "decision_table"
    primary_marker: Key = ""
    rules: list[DraftRule] = Field(default_factory=list)
    outcomes: dict[str, DraftOutcome] = Field(default_factory=dict)


class DraftSource(DraftModel):
    id: str
    name: str = ""
    url: str = ""
    reference: str = ""
    notes: str = ""
    doi: Optional = None
    pmid: Optional = None


class DraftFinding(DraftModel):
    id: str
    source_id: str = ""
    statement: str = ""
    locator: str = ""
    support: Support = "context"
    rsid: Optional = None
    allele: Optional = None
    phenotype: Optional = None
    population: Optional = None
    quote: Optional = None


class DraftEvidence(DraftModel):
    sources: list[DraftSource] = Field(default_factory=list)
    findings: list[DraftFinding] = Field(default_factory=list)


class DraftEntry(DraftModel):
    schema_version: Literal["1.0"] = "1.0"
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str = ""
    category: TraitCategory
    keywords: list[str] = Field(default_factory=list)
    evidence_level: EvidenceLevel | None = None
    evidence_rationale: str = ""
    texts: DraftTexts = Field(default_factory=DraftTexts)
    markers: list[DraftMarker] = Field(default_factory=list)
    interpretation: DraftInterpretation = Field(default_factory=DraftInterpretation)
    evidence: DraftEvidence = Field(default_factory=DraftEvidence)
    limitations: list[str] = Field(default_factory=list)
    citations: dict[str, list[str]] = Field(default_factory=dict)
    provenance: Provenance
    review: Review = Field(default_factory=Review)

    @classmethod
    def from_entry(cls, entry: TraitEntry) -> "DraftEntry":
        return cls.model_validate(entry.model_dump(mode="json"))


# A result per number of copies of the counted allele, as the pipeline writes
# them; two may share a label ("Slow" for none and for one copy).
COPY_OUTCOMES = ("no_copies", "one_copy", "two_copies")


def empty_draft(trait_id: str, name: str, category: TraitCategory) -> DraftEntry:
    """A new manual draft: nothing written, the three results by number of
    copies and the "couldn't read your DNA" result already there to be
    written (every decision table needs it)."""
    outcomes = {key: DraftOutcome() for key in COPY_OUTCOMES}
    outcomes[UNAVAILABLE] = DraftOutcome(tone="uncertain")
    return DraftEntry(
        id=trait_id,
        name=name,
        category=category,
        interpretation=DraftInterpretation(outcomes=outcomes),
        provenance=Provenance(method="manual"),
    )


def strict_data(draft: DraftEntry) -> dict:
    """The draft as the strict model reads it: unset values left out, so they
    are reported as missing, and an educational entry without rules."""
    data = draft.model_dump(mode="json", exclude_none=True)
    for marker in data["markers"]:
        marker["rsid"] = marker["rsid"].strip().lower()
    interpretation = data["interpretation"]
    interpretation["primary_marker"] = interpretation["primary_marker"].lower()
    if draft.interpretation.strategy == EDUCATIONAL:
        data["interpretation"].pop("primary_marker", None)
        data["interpretation"].pop("rules", None)
    return data


def to_entry(draft: DraftEntry) -> TraitEntry:
    """The strict entry; ``ValidationError`` while anything is missing."""
    return TraitEntry.model_validate(strict_data(draft))


class MissingItem(BaseModel):
    """One thing the strict model still refuses, with the field it is about
    (a ``field_paths``-style path, or a list such as ``texts.layers.simple``;
    empty for the entry as a whole)."""

    path: str
    message: str


def missing(draft: DraftEntry) -> list[MissingItem]:
    """What keeps the draft from being a complete entry; empty when done.
    The links are checked here too: the strict model reaches them only once
    every other field is valid."""
    try:
        to_entry(draft)
    except ValidationError as error:
        items = link_problems(draft)
        refused = []
        for problem in error.errors():
            path = _path(tuple(problem["loc"]), draft)
            refused.append(MissingItem(path=path, message=_message(path, problem)))
        for item in refused:
            if item not in items and not item.message.startswith(LINK_ERRORS):
                items.append(item)
        # Never "nothing missing" while the strict model refuses the draft.
        return items or refused
    return []


# The strict model's own messages about links, reported by link_problems.
LINK_ERRORS = ("citations:", "ids used by a source and a finding")


def link_problems(draft: DraftEntry) -> list[MissingItem]:
    """Links to a field that is gone or to an id that is not a source or a
    finding, and ids used by both a source and a finding."""
    sources = {source.id for source in draft.evidence.sources}
    findings = {finding.id for finding in draft.evidence.findings}
    items = [
        MissingItem(
            path="",
            message=f"{label(f'evidence.sources.{i}')} and " f"finding {i} share an id",
        )
        for i in sorted(sources & findings)
    ]
    paths = set(field_paths(draft))
    for path, ids in draft.citations.items():
        if path not in paths:
            items.append(
                MissingItem(path=path, message=f"{path}: linked, but the field is gone")
            )
        unknown = sorted(set(ids) - sources - findings)
        if unknown:
            items.append(
                MissingItem(
                    path=path,
                    message=f"{label(path)}: links {', '.join(unknown)}, which is "
                    "not a source or a finding",
                )
            )
    return items


# --- readable paths and messages ----------------------------------------------

STRATEGIES = ("decision_table", "educational")


def _at(items: list, index: object) -> object | None:
    return items[index] if isinstance(index, int) and index < len(items) else None


def _join(parts: tuple) -> str:
    text = ""
    for part in parts:
        text += f"[{part}]" if isinstance(part, int) else f".{part}"
    return text.lstrip(".")


def _path(loc: tuple, draft: DraftEntry) -> str:
    """The pydantic location as a field path: markers and sources by id,
    genotypes and results by name instead of their position."""
    if not loc:
        return ""
    head, rest = loc[0], loc[1:]
    if head == "interpretation":
        if rest and rest[0] in STRATEGIES:
            rest = rest[1:]
        if rest and rest[0] == "outcomes":
            return _join(rest)
        if rest and rest[0] == "rules":
            rule = _at(draft.interpretation.rules, rest[1] if len(rest) > 1 else None)
            return f"rules.{rule.genotype}" if isinstance(rule, DraftRule) else "rules"
        return _join(("interpretation", *rest))
    if head == "markers" and rest:
        marker = _at(draft.markers, rest[0])
        if not isinstance(marker, DraftMarker):
            return "markers"
        where = f"markers.{marker.rsid.lower() or f'#{rest[0] + 1}'}"
        sub = rest[1:]
        if len(sub) >= 2 and sub[0] == "placements":
            placement = _at(marker.placements, sub[1])
            if isinstance(placement, DraftPlacement):
                return f"{where}.placements.{placement.genome_build}"
        if len(sub) >= 2 and sub[0] == "genotype_meanings":
            meaning = _at(marker.genotype_meanings, sub[1])
            if isinstance(meaning, DraftMeaning):
                return _join((f"{where}.genotypes.{meaning.genotype}", *sub[2:]))
        if sub and sub[0] == "alleles":
            return f"{where}.alleles"
        return _join((where, *sub))
    if head == "evidence" and len(rest) >= 2 and rest[0] in ("sources", "findings"):
        items = getattr(draft.evidence, rest[0])
        item = _at(items, rest[1])
        name = item.id if item is not None else f"#{rest[1]}"  # type: ignore[attr-defined]
        return _join((f"evidence.{rest[0]}.{name}", *rest[2:]))
    return _join(loc)


GROUP_NAMES = {
    "layers.simple": "Simple layer",
    "layers.genetic": "Genetic layer",
    "layers.technical": "Technical layer",
    "practical_takeaway": "Practical takeaway",
    "research_spotlight": "Research spotlight",
}
FIELD_NAMES = {
    "name": "Name",
    "keywords": "Keywords",
    "evidence_level": "Evidence level",
    "evidence_rationale": "Why this evidence level",
    "limitations": "Limitations",
    "markers": "Markers",
    "evidence.sources": "Sources",
    "evidence.findings": "Findings",
    "texts.description": "Description",
    "texts.simple_summary": "Simple summary",
    "texts.technical_summary": "Technical summary",
    "texts.model_limit_summary": "Model limit summary",
    "interpretation.primary_marker": "Primary marker",
    "rules": "Rules",
    **{f"texts.{key}": name for key, name in GROUP_NAMES.items()},
}
LEAF_NAMES = {
    "headline_tooltip": "headline tooltip",
    "card_tooltip": "card tooltip",
    "outcome_summary": "summary",
    "finding_ids": "findings",
    "genotype_meanings": "genotype rows",
    "source_id": "source",
    "url": "link",
}
NOUNS = {
    "keywords": "keyword",
    "limitations": "limitation",
    "markers": "marker",
    "sources": "source",
    "findings": "finding",
    "finding_ids": "linked finding",
    "placements": "position",
    "genotype_meanings": "genotype row",
    "rules": "rule",
    "alleles": "allele",
}


def label(path: str) -> str:
    """ "texts.layers.simple[0].body" -> "Simple layer, section 1 body"."""
    if path in FIELD_NAMES:
        return FIELD_NAMES[path]
    section = re.fullmatch(r"texts\.([a-z_.]+)\[(\d+)\](?:\.(\w+))?", path)
    if section and section.group(1) in GROUP_NAMES:
        name = f"{GROUP_NAMES[section.group(1)]}, section {int(section.group(2)) + 1}"
        return f"{name} {section.group(3)}" if section.group(3) else name
    limitation = re.fullmatch(r"limitations\[(\d+)\]", path)
    if limitation:
        return f"Limitation {int(limitation.group(1)) + 1}"
    parts = path.split(".")
    if parts[0] == "markers" and len(parts) > 1:
        rest = [p for p in parts[2:] if p not in ("genotypes", "placements")]
        return " ".join([parts[1], *(LEAF_NAMES.get(p, p) for p in rest)])
    if parts[0] == "outcomes" and len(parts) > 1:
        rest = [LEAF_NAMES.get(p, p) for p in parts[2:]]
        return " ".join([f"Result “{parts[1]}”", *rest])
    if parts[0] == "rules" and len(parts) > 1:
        return f"Rule for {parts[1]}"
    if parts[0] == "evidence" and len(parts) > 2:
        kind = "Source" if parts[1] == "sources" else "Finding"
        rest = [LEAF_NAMES.get(p, p) for p in parts[3:]]
        return " ".join([f"{kind} {parts[2]}", *rest])
    return path


def _message(path: str, problem: ErrorDetails) -> str:
    kind = problem["type"]
    text = str(problem["msg"]).removeprefix("Value error, ")
    where = label(path) if path else ""
    if path == "interpretation.primary_marker":
        return f"{where}: choose the marker that decides the result"
    if kind == "missing" and path in ("evidence_level", "category"):
        return f"{where}: not chosen yet"
    if kind in ("missing", "string_too_short"):
        return f"{where}: not written yet" if where else text
    if kind == "too_short":
        last = re.sub(r"\[\d+\]$", "", path).rsplit(".", 1)[-1]
        if last == "alleles":
            return f"{where}: two letters needed"
        group = path.removeprefix("texts.")
        if group in GROUP_NAMES:
            return f"{where} needs at least one section"
        return f"{where}: add at least one {NOUNS.get(last, 'item')}"
    if kind == "string_pattern_mismatch":
        hints = {
            "url": "must start with http:// or https://",
            "chromosome": "must be a chromosome from 1 to 22",
            "pmid": "is digits only",
            "rsid": "must look like rs123",
        }
        last = path.rsplit(".", 1)[-1]
        return f"{where}: {hints.get(last, 'is not valid')}"
    if kind in ("int_parsing", "int_type", "greater_than"):
        return f"{where}: a position above 0 is needed"
    if kind == "value_error" or not where:
        return text
    return f"{where}: {text}"


# --- preview of a half-written draft --------------------------------------------


class PreviewUnavailable(ValueError):
    """The draft lacks what the pages are built from (markers, alleles,
    positions, rules); the message says what."""


def _filled(text: str) -> str:
    return text if text.strip() else PLACEHOLDER


def _filled_sections(sections: list[DraftSection]) -> list[DraftSection]:
    sections = sections or [DraftSection()]
    return [
        section.model_copy(
            update={"title": _filled(section.title), "body": _filled(section.body)}
        )
        for section in sections
    ]


def previewable(draft: DraftEntry) -> TraitEntry:
    """The draft as a complete entry for the preview: missing text reads
    "Not written yet." (in the preview only, never saved), and links that do
    not resolve yet are left out. ``PreviewUnavailable`` when the draft lacks
    the facts a page is built from."""
    try:
        return to_entry(draft)
    except ValidationError:
        pass
    data = draft.model_copy(deep=True)
    data.name = _filled(data.name)
    data.keywords = [k for k in data.keywords if k.strip()] or [PLACEHOLDER]
    data.evidence_level = data.evidence_level or "limited"
    data.evidence_rationale = _filled(data.evidence_rationale)
    texts = data.texts
    for name in (
        "description",
        "simple_summary",
        "technical_summary",
        "model_limit_summary",
    ):
        setattr(texts, name, _filled(getattr(texts, name)))
    for layer in ("simple", "genetic", "technical"):
        setattr(texts.layers, layer, _filled_sections(getattr(texts.layers, layer)))
    texts.practical_takeaway = _filled_sections(texts.practical_takeaway)
    texts.research_spotlight = _filled_sections(texts.research_spotlight)
    data.limitations = [_filled(item) for item in data.limitations] or [PLACEHOLDER]

    evidence = data.evidence
    if not evidence.sources:
        evidence.sources = [DraftSource(id="preview_source")]
    for source in evidence.sources:
        source.name = _filled(source.name)
        source.reference = _filled(source.reference)
        source.notes = _filled(source.notes)
        if not re.fullmatch(r"https?://\S+", source.url):
            source.url = PREVIEW_URL
        if source.pmid and not source.pmid.isdigit():
            source.pmid = None
    source_ids = {source.id for source in evidence.sources}
    if not evidence.findings:
        evidence.findings = [DraftFinding(id="preview_finding")]
    for finding in evidence.findings:
        if finding.source_id not in source_ids:
            finding.source_id = evidence.sources[0].id
        finding.statement = _filled(finding.statement)
        finding.locator = _filled(finding.locator)
    finding_ids = {finding.id for finding in evidence.findings}

    if not data.markers:
        raise PreviewUnavailable("add a marker first")
    for marker in data.markers:
        name = marker.rsid or "a marker"
        if not re.fullmatch(r"rs\d+", marker.rsid.lower()):
            raise PreviewUnavailable(f"{name}: type its rsID")
        if len(set(marker.alleles)) != 2 or not set(marker.alleles) <= set("ACGT"):
            raise PreviewUnavailable(f"{name}: type its two alleles")
        if not any(p.chromosome and p.position for p in marker.placements):
            raise PreviewUnavailable(f"{name}: type a chromosome and position")
        marker.placements = [
            p for p in marker.placements if p.chromosome and p.position
        ]
        marker.gene = _filled(marker.gene)
        marker.summary = _filled(marker.summary)
        marker.finding_ids = [i for i in marker.finding_ids if i in finding_ids] or [
            evidence.findings[0].id
        ]
        rows = {m.genotype: m for m in marker.genotype_meanings}
        meanings = []
        for genotype in sorted(all_genotypes(marker.alleles)):
            row = rows.get(genotype) or DraftMeaning(genotype=genotype)
            meanings.append(
                row.model_copy(
                    update={
                        "meaning": _filled(row.meaning),
                        "effect": _filled(row.effect),
                    }
                )
            )
        marker.genotype_meanings = meanings

    outcomes = data.interpretation.outcomes
    if data.interpretation.strategy == "decision_table":
        outcomes.setdefault(UNAVAILABLE, DraftOutcome(tone="uncertain"))
        if not data.interpretation.primary_marker:
            data.interpretation.primary_marker = data.markers[0].rsid
    for outcome in outcomes.values():
        for name in ("label", "headline", "headline_tooltip", "card_tooltip"):
            setattr(outcome, name, _filled(getattr(outcome, name)))
        outcome.outcome_summary = _filled(outcome.outcome_summary)
        outcome.finding_ids = [i for i in outcome.finding_ids if i in finding_ids]
    for marker in data.markers:
        for meaning in marker.genotype_meanings:
            if meaning.outcome not in outcomes:
                meaning.outcome = None
    for section_list in (
        texts.layers.simple,
        texts.layers.genetic,
        texts.layers.technical,
        texts.practical_takeaway,
        texts.research_spotlight,
    ):
        for section in section_list:
            section.finding_ids = [i for i in section.finding_ids if i in finding_ids]
    data.citations = {}  # links are not shown on the public pages
    try:
        return to_entry(data)
    except ValidationError as error:
        items = [_message(_path(tuple(p["loc"]), data), p) for p in error.errors()]
        raise PreviewUnavailable("; ".join(dict.fromkeys(items))) from error
