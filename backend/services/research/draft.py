"""Model drafter.

Contract used by ``run.py``::

    prompt_version(prompts_dir) -> str
    draft_entry(seed, resolved, alleles, sources, findings, documents, *, llm,
                prompts_dir, provenance) -> TraitEntry

- Prompts live under ``curation/prompts/`` (system and user templates plus the
  JSON schema of ``DraftContent``); ``prompt_version`` is a short hash of them.
- The model answers with a ``DraftContent`` JSON object; it is validated and
  assembled with ``assemble.assemble_entry``. On a validation error the model is
  asked once more with the error text; a second failure raises ``DraftError``
  and ``run.py`` falls back to the template drafter.
- The model sees the markers, alleles, sources, findings and short paper
  excerpts but writes none of them: a reply that names a marker outside
  ``resolved`` or cites a finding id that does not exist is rejected. It only
  ever cites finding ids.
- The decision logic is ``templates.plan_entry``'s: a reply whose strategy,
  primary marker, rules or outcome tones differ from the plan is rejected (and
  retried once), so the model cannot invert the table."""

import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path

from pydantic import ValidationError

from backend.models.trait import (
    EDUCATIONAL,
    UNAVAILABLE,
    Allele,
    Finding,
    Provenance,
    Source,
    Tone,
    TraitEntry,
)

from .assemble import assemble_entry
from .llm import LLMClient
from .templates import OUTCOME_KEYS, Plan, plan_entry
from .types import Document, DraftContent, ResolvedMarker, Seed

SYSTEM_PROMPT = "draft-entry.system.md"
USER_PROMPT = "draft-entry.user.md"
SCHEMA = "draft-entry.schema.json"
MAX_DOCUMENTS = 8
EXCERPT_CHARS = 500
PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")
CORRECTION = """## Correction needed

Your previous answer was rejected for this reason:

{reason}

Return the whole JSON object again with this fixed; keep everything else as it was."""


class DraftError(RuntimeError):
    """The model could not produce a valid draft, or a prompt file is unusable."""


def prompt_version(prompts_dir: Path) -> str:
    """A short content hash of every prompt file, so drafts record what asked."""
    digest = hashlib.sha256()
    for path in sorted(prompts_dir.glob("*")) if prompts_dir.is_dir() else []:
        if path.is_file():
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def draft_entry(
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    documents: list[Document],
    *,
    llm: LLMClient,
    prompts_dir: Path,
    provenance: Provenance,
) -> TraitEntry:
    system = _read(prompts_dir / SYSTEM_PROMPT)
    user = render_user_prompt(
        _read(prompts_dir / USER_PROMPT),
        seed,
        resolved,
        alleles,
        sources,
        findings,
        documents,
        schema=_read(prompts_dir / SCHEMA),
    )
    plan = plan_entry(seed, resolved, alleles, findings)
    attempt, reason = user, ""
    for _ in range(2):
        reply = llm.complete_json(system, attempt)
        reply.pop("_meta", None)
        try:
            content = DraftContent.model_validate(reply)
            guard_content(content, resolved, findings)
            guard_plan(content, plan, alleles)
            return assemble_entry(
                seed, resolved, alleles, sources, findings, content, provenance
            )
        except ValueError as error:  # pydantic's ValidationError is a ValueError
            reason = describe(error)
            attempt = f"{user}\n\n{CORRECTION.format(reason=reason)}"
    raise DraftError(f"the model's draft failed validation twice; last error: {reason}")


def guard_content(
    content: DraftContent,
    resolved: dict[str, ResolvedMarker],
    findings: list[Finding],
) -> None:
    """The model may not add markers, choose a primary marker that is not one,
    or cite findings that do not exist. Raises ``ValueError``."""
    markers = ", ".join(resolved)
    named = [
        (f"genotype_meanings[{index}]", meaning.rsid)
        for index, meaning in enumerate(content.genotype_meanings)
    ]
    named += [("marker_summaries", rsid) for rsid in content.marker_summaries]
    named += [("marker_finding_ids", rsid) for rsid in content.marker_finding_ids]
    if content.strategy == "decision_table" and content.primary_marker:
        named.append(("primary_marker", content.primary_marker))
    for slot, rsid in named:
        if rsid not in resolved:
            raise ValueError(
                f"{slot} names {rsid}, which is not one of the markers ({markers}); "
                "do not add markers"
            )
    known = {finding.id for finding in findings}
    for slot, ids in citations(content):
        unknown = sorted(set(ids) - known)
        if unknown:
            raise ValueError(
                f"{slot} cites unknown finding ids {unknown}; cite only the ids "
                "listed under Findings"
            )


def expected_table(
    plan: Plan, alleles: dict[str, list[Allele]]
) -> tuple[dict[str, str], dict[str, Tone]]:
    """The rules (genotype -> outcome key) and outcome tones the plan allows."""
    if plan.strategy == "educational":
        return {}, {EDUCATIONAL: "uncertain"}
    allele = plan.effect[plan.primary]
    rules: dict[str, str] = {}
    tones: dict[str, Tone] = {}
    for genotype in plan.genotypes(plan.primary, alleles):
        copies = genotype.count(allele)
        rules[_genotype(genotype)] = OUTCOME_KEYS[copies]
        tones[OUTCOME_KEYS[copies]] = plan.tone(copies)
    return rules, tones


def guard_plan(
    content: DraftContent, plan: Plan, alleles: dict[str, list[Allele]]
) -> None:
    """The model writes the words of the table, never its logic: strategy,
    primary marker, every rule and every outcome tone must be the plan's, and
    only the primary marker's genotype meanings may name an outcome (a context
    marker's outcome would be shown as agreeing or disagreeing).
    Raises ``ValueError``."""
    if content.strategy != plan.strategy:
        raise ValueError(
            f'strategy is "{content.strategy}"; the plan says "{plan.strategy}"'
        )
    rules, tones = expected_table(plan, alleles)
    deciding = plan.primary if plan.strategy == "decision_table" else None
    for meaning in content.genotype_meanings:
        if meaning.rsid != deciding and meaning.outcome is not None:
            raise ValueError(
                f"genotype meaning {meaning.genotype} of {meaning.rsid} has outcome "
                f'"{meaning.outcome}"; only the primary marker\'s meanings carry an '
                'outcome, every other meaning has "outcome": null'
            )
    if plan.strategy == "decision_table":
        if content.primary_marker != plan.primary:
            raise ValueError(
                f"primary_marker is {content.primary_marker}; the plan says "
                f"{plan.primary}"
            )
        written: dict[str, str] = {}
        for rule in content.rules:
            written[_genotype(rule.genotype)] = rule.outcome
        if written != rules:
            raise ValueError(
                f"rules are {written}; the plan says exactly {rules} (genotype -> "
                "outcome key)"
            )
        for meaning in content.genotype_meanings:
            if meaning.rsid != plan.primary or meaning.outcome is None:
                continue
            expected = rules.get(_genotype(meaning.genotype))
            if meaning.outcome != expected:
                raise ValueError(
                    f"genotype meaning {meaning.genotype} of {meaning.rsid} has "
                    f'outcome "{meaning.outcome}"; its rule says "{expected}"'
                )
    elif content.rules:
        raise ValueError("an educational entry has no rules; return rules: []")
    written_tones = {
        outcome.key: outcome.tone
        for outcome in content.outcomes
        if outcome.key != UNAVAILABLE  # added by assemble_entry when missing
    }
    if written_tones != tones:
        raise ValueError(
            f"outcomes are {written_tones} (key: tone); the plan says exactly "
            f"{tones}"
        )


def _genotype(genotype: str) -> str:
    return "".join(sorted(genotype.strip().upper()))


def citations(content: DraftContent) -> Iterator[tuple[str, list[str]]]:
    """Every place of a draft that cites findings."""
    groups = {
        "simple": content.simple,
        "genetic": content.genetic,
        "technical": content.technical,
        "practical_takeaway": content.practical_takeaway,
        "research_spotlight": content.research_spotlight,
    }
    for slot, sections in groups.items():
        for index, section in enumerate(sections):
            yield f"{slot}[{index}]", section.finding_ids
    for outcome in content.outcomes:
        yield f"outcome {outcome.key}", outcome.finding_ids
    for rsid, ids in content.marker_finding_ids.items():
        yield f"marker_finding_ids[{rsid}]", ids


def describe(error: ValueError) -> str:
    """The validation problems as one readable text for the retry prompt."""
    if isinstance(error, ValidationError):
        text = "\n".join(
            f"- {'.'.join(str(part) for part in item['loc']) or 'content'}: "
            f"{item['msg']}"
            for item in error.errors()
        )
    else:
        text = str(error)
    return text[:3000]


def render_user_prompt(
    template: str,
    seed: Seed,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    documents: list[Document],
    *,
    schema: str,
) -> str:
    """Fill the ``{{placeholders}}`` of the user template with the fixed facts."""
    plan = plan_entry(seed, resolved, alleles, findings)
    fields = {
        "trait_name": seed.name,
        "trait_id": seed.trait_id,
        "category": seed.category,
        "synonyms": ", ".join(seed.synonyms) or "none recorded",
        "keywords": ", ".join(seed.keywords) or "none recorded",
        "markers": "\n".join(_marker_lines(resolved, alleles, findings, plan)),
        "plan": "\n".join(_plan_lines(plan, resolved, alleles)),
        "sources": "\n".join(
            f"- {source.id}: {source.name}; {source.reference}" for source in sources
        ),
        "findings": json.dumps(
            [f.model_dump(mode="json", exclude_none=True) for f in findings],
            indent=2,
            ensure_ascii=False,
        ),
        "documents": "\n".join(_document_lines(documents))
        or "No paper text was fetched.",
        "schema": schema.strip(),
    }
    text = template
    for key, value in fields.items():
        text = text.replace("{{" + key + "}}", value)
    unfilled = PLACEHOLDER.findall(text)
    if unfilled:
        raise DraftError(
            f"the user prompt template has unknown placeholders: {unfilled}"
        )
    return text


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise DraftError(f"prompt file {path.name} cannot be read: {error}") from error


def _marker_lines(
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    findings: list[Finding],
    plan: Plan,
) -> list[str]:
    lines = []
    for rsid, marker in resolved.items():
        first, second = alleles[rsid]
        genotypes = ", ".join(plan.genotypes(rsid, alleles))
        ids = ", ".join(f.id for f in findings if f.rsid == rsid) or "none"
        lines.append(
            f"- {rsid} in {marker.gene or 'an intergenic region'}: studied alleles "
            f"{first} and {second}; genotypes to cover: {genotypes}; findings "
            f"about it: {ids}"
        )
    return lines


def _plan_lines(
    plan: Plan, resolved: dict[str, ResolvedMarker], alleles: dict[str, list[Allele]]
) -> list[str]:
    if plan.strategy == "educational":
        return [
            '- strategy: "educational" (no supporting finding names an allele of '
            "any marker for the trait itself); primary_marker: null; rules: []",
            '- outcomes: exactly one, with key "educational" and tone "uncertain", '
            "citing the findings it rests on",
            '- every genotype meaning has "outcome": null',
        ]
    allele = plan.effect[plan.primary]
    rules = ", ".join(
        f'{genotype} -> "{OUTCOME_KEYS[genotype.count(allele)]}" '
        f"(tone {plan.tone(genotype.count(allele))})"
        for genotype in plan.genotypes(plan.primary, alleles)
    )
    lines = [
        f'- strategy: "decision_table"; primary_marker: "{plan.primary}"',
        f"- counted allele: {allele}, named by supporting finding "
        f"{plan.support[plan.primary][0].id}; outcome keys by copies of {allele}: "
        f"{rules}",
        "- rules: exactly those three genotype -> outcome pairs; every genotype "
        f"meaning of {plan.primary} carries the same outcome key as its rule",
        '- outcomes: exactly those three keys (the "unavailable" outcome is added '
        "for you; do not write it)",
    ]
    if plan.dominant:
        lines.append(
            "- one copy counts as likely because a supporting finding describes the "
            "effect as dominant; say so in the one_copy texts"
        )
    else:
        lines.append(
            "- one copy is uncertain: the included studies do not settle whether one "
            "copy is enough; say so in the one_copy texts"
        )
    others = [rsid for rsid in resolved if rsid != plan.primary]
    if others:
        lines.append(
            f"- context markers {', '.join(others)}: genotype meanings with "
            '"outcome": null; no rules for them'
        )
    return lines


def _document_lines(documents: list[Document]) -> list[str]:
    lines = []
    for document in documents[:MAX_DOCUMENTS]:
        excerpt = " ".join(document.abstract.split())
        if len(excerpt) > EXCERPT_CHARS:
            excerpt = excerpt[:EXCERPT_CHARS].rsplit(" ", 1)[0] + " ..."
        details = ", ".join(
            part for part in (document.authors, document.year, document.journal) if part
        )
        lines.append(
            f"- {document.id} ({details or 'no citation details'}): {document.title}\n"
            f"  {excerpt or 'No abstract text.'}"
        )
    return lines
