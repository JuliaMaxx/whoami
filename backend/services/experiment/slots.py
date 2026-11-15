"""Flatten a trait entry into named slots under stable dotted paths.

``slots`` holds the prose a reader sees; ``facts`` holds what can be checked
against a database or a paper (alleles, placements, rules, citations,
identifiers). The two are compared separately, and a readability score names
the slot it rates by the same path.

A titled paragraph is named by its block and its title, for example
``texts.layers.simple[Why it matters].body``, not by its position, so a
paragraph inserted above it does not rename it. A title used twice in one block
gets `` (2)``, `` (3)`` and so on after it."""

from backend.models.trait import DecisionTable, TraitEntry

SectionKeys = dict[str, str]  # "layers.simple[0]" -> "layers.simple[<title>]"


def section_keys(entry: TraitEntry) -> SectionKeys:
    """The stable name of every titled paragraph, by its position slot."""
    keys: SectionKeys = {}
    seen: dict[tuple[str, str], int] = {}
    for slot, section in entry.sections():
        block = slot.split("[", 1)[0]
        count = seen[(block, section.title)] = seen.get((block, section.title), 0) + 1
        title = section.title if count == 1 else f"{section.title} ({count})"
        keys[slot] = f"{block}[{title}]"
    return keys


def slots(entry: TraitEntry, keys: SectionKeys | None = None) -> dict[str, str]:
    """Every human-readable text of an entry, keyed by its path. ``keys``
    overrides the paragraph names, which the diff uses to pair a retitled
    paragraph with its approved version."""
    keys = section_keys(entry) if keys is None else keys
    texts = entry.texts
    found: dict[str, str] = {
        "name": entry.name,
        "keywords": "; ".join(entry.keywords),
        "evidence_rationale": entry.evidence_rationale,
        "texts.description": texts.description,
        "texts.simple_summary": texts.simple_summary,
        "texts.technical_summary": texts.technical_summary,
        "texts.model_limit_summary": texts.model_limit_summary,
    }
    for slot, section in entry.sections():
        found[f"texts.{keys[slot]}.title"] = section.title
        found[f"texts.{keys[slot]}.body"] = section.body
    for marker in entry.markers:
        prefix = f"markers[{marker.rsid}]"
        found[f"{prefix}.summary"] = marker.summary
        for meaning in marker.genotype_meanings:
            found[f"{prefix}.meanings[{meaning.genotype}].meaning"] = meaning.meaning
            found[f"{prefix}.meanings[{meaning.genotype}].effect"] = meaning.effect
    for key, outcome in entry.interpretation.outcomes.items():
        prefix = f"outcomes[{key}]"
        found[f"{prefix}.label"] = outcome.label
        found[f"{prefix}.headline"] = outcome.headline
        found[f"{prefix}.headline_tooltip"] = outcome.headline_tooltip
        found[f"{prefix}.card_tooltip"] = outcome.card_tooltip
        found[f"{prefix}.outcome_summary"] = outcome.outcome_summary
    for index, limitation in enumerate(entry.limitations):
        found[f"limitations[{index}]"] = limitation
    for source in entry.evidence.sources:
        prefix = f"sources[{source.id}]"
        found[f"{prefix}.name"] = source.name
        found[f"{prefix}.reference"] = source.reference
        found[f"{prefix}.notes"] = source.notes
    for finding in entry.evidence.findings:
        prefix = f"findings[{finding.id}]"
        found[f"{prefix}.statement"] = finding.statement
        found[f"{prefix}.locator"] = finding.locator
        optional = {
            "phenotype": finding.phenotype,
            "population": finding.population,
            "quote": finding.quote,
        }
        for name, value in optional.items():
            if value is not None:
                found[f"{prefix}.{name}"] = value
    return found


def facts(entry: TraitEntry, keys: SectionKeys | None = None) -> dict[str, str]:
    """The checkable facts of an entry, keyed by path, kept apart from the prose."""
    keys = section_keys(entry) if keys is None else keys
    found: dict[str, str] = {
        "id": entry.id,
        "category": entry.category,
        "evidence_level": entry.evidence_level,
        "interpretation.strategy": entry.interpretation.strategy,
    }
    for slot, section in entry.sections():
        found[f"texts.{keys[slot]}.finding_ids"] = _ids(section.finding_ids)
    for marker in entry.markers:
        prefix = f"markers[{marker.rsid}]"
        found[f"{prefix}.gene"] = marker.gene
        found[f"{prefix}.alleles"] = "/".join(sorted(marker.alleles))
        for placement in marker.placements:
            found[f"{prefix}.placements[{placement.genome_build}]"] = (
                f"chr{placement.chromosome}:{placement.position}"
            )
        for meaning in marker.genotype_meanings:
            if meaning.outcome is not None:
                found[f"{prefix}.meanings[{meaning.genotype}].outcome"] = (
                    meaning.outcome
                )
        found[f"{prefix}.finding_ids"] = _ids(marker.finding_ids)
    interpretation = entry.interpretation
    if isinstance(interpretation, DecisionTable):
        found["interpretation.primary_marker"] = interpretation.primary_marker
        for rule in interpretation.rules:
            found[f"rules[{rule.genotype}]"] = rule.outcome
    for key, outcome in interpretation.outcomes.items():
        found[f"outcomes[{key}].tone"] = outcome.tone
        found[f"outcomes[{key}].finding_ids"] = _ids(outcome.finding_ids)
    for source in entry.evidence.sources:
        prefix = f"sources[{source.id}]"
        found[f"{prefix}.url"] = source.url
        if source.doi is not None:
            found[f"{prefix}.doi"] = source.doi
        if source.pmid is not None:
            found[f"{prefix}.pmid"] = source.pmid
    for finding in entry.evidence.findings:
        prefix = f"findings[{finding.id}]"
        found[f"{prefix}.source_id"] = finding.source_id
        found[f"{prefix}.support"] = finding.support
        if finding.rsid is not None:
            found[f"{prefix}.rsid"] = finding.rsid
        if finding.allele is not None:
            found[f"{prefix}.allele"] = finding.allele
    return found


def _ids(ids: list[str]) -> str:
    """Citations as a set: the order of finding ids carries no meaning."""
    return ", ".join(sorted(ids))
