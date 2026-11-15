"""Allele orientation, assembly into a valid entry, and the automatic checks."""

import json
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import Finding, Placement, TraitEntry
from backend.services.research.assemble import assemble_entry, studied_alleles
from backend.services.research.checks import check_entry, has_errors
from backend.services.research.types import CheckResult, ResolvedMarker

from . import fakes

ROOT = Path(__file__).resolve().parents[4]


def marker(alleles: list[str], reference: str = "G") -> ResolvedMarker:
    return ResolvedMarker(
        rsid="rs4988235",
        gene="MCM6",
        reference_allele=reference,  # type: ignore[arg-type]
        alleles=alleles,  # type: ignore[arg-type]
        placements=[Placement(genome_build="GRCh38", chromosome="2", position=1)],
        url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/4988235",
    )


def test_studied_alleles_follow_the_literature_on_the_forward_strand() -> None:
    assert studied_alleles(marker(["G", "A"]), None) == (["G", "A"], None)
    assert studied_alleles(marker(["G", "A"]), "A") == (["G", "A"], None)
    assert studied_alleles(marker(["G", "A"]), "G") == (["G", "A"], None)


def test_complement_of_the_common_alternate_is_a_reverse_strand_report() -> None:
    pair, warning = studied_alleles(marker(["G", "A"]), "T")
    assert pair == ["G", "A"] and warning and "reverse strand" in warning
    # Multi-allelic site: T is a rare alternate, but its complement A is the
    # common one, so the literature's "-13910 C>T" is the reverse strand.
    pair, warning = studied_alleles(marker(["G", "A", "C", "T"]), "T")
    assert pair == ["G", "A"] and warning
    pair, warning = studied_alleles(marker(["G", "A", "C", "T"]), "C")
    assert pair == ["G", "C"], "a rare alternate on its own"
    assert warning and "reverse strand" not in warning and "C/G pair" in warning
    pair, warning = studied_alleles(marker(["G", "A"]), "C")
    assert pair == ["G", "A"] and warning, "C is the reference G, reverse strand"
    with pytest.raises(ValueError):
        studied_alleles(marker(["A", "T"], reference="A"), "C")


def test_a_t_and_c_g_sites_always_warn() -> None:
    pair, warning = studied_alleles(marker(["A", "T"], reference="A"), None)
    assert pair == ["A", "T"] and warning and "A/T or C/G pair" in warning
    pair, warning = studied_alleles(marker(["C", "G"], reference="C"), "G")
    assert pair == ["C", "G"] and warning and "A/T or C/G pair" in warning


def test_assembled_entry_validates_and_gets_an_unavailable_outcome() -> None:
    entry = assemble_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        fakes.findings(),
        fakes.content(),
        fakes.provenance(),
    )
    assert entry.id == "alcohol_flush" and entry.provenance.method == "pipeline"
    assert entry.markers[0].placements[0].position == 112241766
    assert set(entry.interpretation.outcomes) == {
        "no_copies",
        "one_copy",
        "two_copies",
        "unavailable",
    }
    assert entry.interpretation.outcomes["unavailable"].tone == "uncertain"
    assert "ALDH2" in entry.keywords and "flushing" in entry.keywords
    assert entry.review.status == "draft"
    assert not has_errors(check_entry(entry, fakes.resolved(), fakes.documents()))


def test_checks_catch_what_the_schema_cannot() -> None:
    content = fakes.content()
    content.simple[0].finding_ids = []
    content.outcomes[1].outcome_summary = "About 70 percent flush."
    content.outcomes[2].headline_tooltip = "Two copies, enzyme nearly absent."
    content.outcomes[2].card_tooltip = "Two copies found."
    content.outcomes[2].outcome_summary = "Two copies were found."
    findings = fakes.findings()
    findings[0] = findings[0].model_copy(update={"quote": "not in the abstract"})
    entry = assemble_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        findings,
        content,
        fakes.provenance(),
    )
    wrong = fakes.resolved()
    wrong["rs671"] = wrong["rs671"].model_copy(update={"alleles": ["G", "C"]})
    names = {
        (check.name, check.level)
        for check in check_entry(entry, wrong, fakes.documents())
    }
    assert ("uncited_section", "error") in names
    assert ("number_in_outcome", "error") in names
    assert ("outcome_wording", "error") in names
    assert ("allele_orientation", "error") in names
    assert ("quote_not_verbatim", "error") in names
    assert ("marker_unresolved", "error") in {
        (c.name, c.level) for c in check_entry(entry, {}, [])
    }


def test_checks_reject_quantities_in_words_and_odd_allele_pairs() -> None:
    content = fakes.content()
    content.outcomes[0].outcome_summary = (
        "In the included studies, seventy percent of carriers flushed."
    )
    content.outcomes[1].card_tooltip = (
        "The odds ratio and the chance of flushing rise in the included research."
    )
    entry = assemble_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        fakes.findings(),
        content,
        fakes.provenance(),
    )
    quantities = [
        check.message
        for check in check_entry(entry, fakes.resolved())
        if check.name == "quantity_in_outcome"
    ]
    assert len(quantities) == 2 and all(" no quantities" in m for m in quantities)
    assert "percent, seventy" in quantities[0]
    assert "chance, odds ratio" in quantities[1]

    def names(alleles: list[str], site: list[str], reference: str = "G") -> set[str]:
        resolved = fakes.resolved()
        resolved["rs671"] = resolved["rs671"].model_copy(
            update={"alleles": site, "reference_allele": reference}
        )
        flipped = entry.model_copy(deep=True)
        flipped.markers[0].alleles = alleles  # type: ignore[assignment]
        return {
            f"{check.name}:{check.level}" for check in check_entry(flipped, resolved)
        }

    reverse = names(["C", "T"], ["G", "A"])
    assert {"allele_orientation:error", "allele_reverse_strand:warning"} <= reverse
    assert "reference_not_studied:error" in reverse
    assert "reference_not_studied:error" in names(["A", "C"], ["G", "A", "C"])
    palindromic = names(["C", "G"], ["C", "G"], reference="C")
    assert "palindromic_site:warning" in palindromic
    assert not {"allele_orientation:error", "reference_not_studied:error"} & palindromic


def entry_from(
    content: Any = None, findings: list[Finding] | None = None
) -> TraitEntry:
    return assemble_entry(
        fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        fakes.sources(),
        findings or fakes.findings(),
        content or fakes.content(),
        fakes.provenance(),
    )


def results_by_name(entry: TraitEntry) -> dict[str, list[CheckResult]]:
    found: dict[str, list[CheckResult]] = {}
    for result in check_entry(entry, fakes.resolved(), fakes.documents()):
        found.setdefault(result.name, []).append(result)
    return found


def test_numbers_are_checked_in_summaries_meanings_and_sections() -> None:
    """Review probe: numbers outside the outcome texts went unflagged."""
    content = fakes.content()
    content.genotype_meanings[1].effect = "80% chance of flushing, odds ratio 7.5"
    content.genotype_meanings[1].meaning = "One copy raises your risk score fourfold."
    content.simple_summary = "Carriers have a 90% probability of flushing."
    content.technical_summary = "Three studies of rs671 in ALDH2 agree on GRCh38."
    content.model_limit_summary = "Severity is not predicted; half of it is unknown."
    extra = " Carriers have about a 70% probability of flushing, odds ratio 7."
    content.simple[0].body += extra
    found = results_by_name(entry_from(content))
    numbers = [r.message for r in found["number_in_text"]]
    assert all(r.level == "error" for r in found["number_in_text"])
    assert any(m.startswith("marker rs671 AG.effect") for m in numbers)
    assert any(m.startswith("texts.simple_summary") for m in numbers)
    quantities = {r.message.split(":")[0] for r in found["quantity_in_text"]}
    assert quantities == {
        "marker rs671 AG.effect",
        "marker rs671 AG.meaning",
        "texts.simple_summary",
        "texts.technical_summary",
        "texts.model_limit_summary",
    }
    assert "fourfold" in " ".join(r.message for r in found["quantity_in_text"])
    [unsupported] = found["unsupported_number"]
    assert unsupported.level == "warning" and "layers.simple[0]" in unsupported.message
    assert "7, 70 is not in" in unsupported.message


def test_a_number_a_cited_finding_states_is_allowed_in_a_section() -> None:
    content = fakes.content()
    content.technical[0].body += " Crabb et al. reported it in 1989 for rs671."
    findings = fakes.findings()
    findings[1] = findings[1].model_copy(
        update={"statement": "rs671 is a G to A change seen in 41.5% of samples."}
    )
    content.genetic[0].body += " The change is seen in 41.5% of samples."
    content.genetic[0].finding_ids = ["f2"]
    found = results_by_name(entry_from(content, findings))
    assert "unsupported_number" not in found, found.get("unsupported_number")
    content.genetic[0].finding_ids = ["f1"]  # the number's finding is not cited
    found = results_by_name(entry_from(content, findings))
    assert "41.5" in found["unsupported_number"][0].message


def test_supporting_findings_naming_different_alleles_conflict() -> None:
    """Review probe: a model finding naming G for the trait itself next to f1
    naming A; strand-flipped letters count as the same allele."""
    flushing_g = Finding(
        id="f3",
        source_id="pmid_2562960",
        statement="The rs671 G allele went with alcohol flushing.",
        locator="Abstract",
        support="supports",
        rsid="rs671",
        allele="G",
        phenotype="alcohol flushing",
        quote="the inactive ALDH2 allele is dominant",
    )
    conflict = results_by_name(entry_from(findings=[*fakes.findings(), flushing_g]))
    [error] = conflict["effect_allele_conflict"]
    assert error.level == "error" and "A (f1); G (f3)" in error.message
    flipped = flushing_g.model_copy(update={"allele": "T"})  # reverse strand of A
    assert "effect_allele_conflict" not in results_by_name(
        entry_from(findings=[*fakes.findings(), flipped])
    )
    # "supports" about another phenotype is mislabeled: flagged for the curator
    other = flushing_g.model_copy(update={"phenotype": "alcohol consumption"})
    assert "effect_allele_conflict" in results_by_name(
        entry_from(findings=[*fakes.findings(), other])
    )
    # a phenotype of the other polarity may name the other allele
    opposite = flushing_g.model_copy(update={"phenotype": "alcohol flush resistance"})
    assert "effect_allele_conflict" not in results_by_name(
        entry_from(findings=[*fakes.findings(), opposite])
    )
    context = flushing_g.model_copy(update={"support": "context"})
    assert "effect_allele_conflict" not in results_by_name(
        entry_from(findings=[*fakes.findings(), context])
    )


def test_a_counted_allele_from_the_model_alone_or_the_reference_warns() -> None:
    found = results_by_name(entry_from())
    [warning] = found["direction_from_model"]
    assert warning.level == "warning" and "f1" in warning.message
    assert "counted_reference_allele" not in found
    gwas = fakes.findings()[0].model_copy(update={"id": "f3", "quote": None})
    found = results_by_name(entry_from(findings=[*fakes.findings(), gwas]))
    assert "direction_from_model" not in found, "a structured finding backs it"
    # a table that counts the reference allele G
    content = fakes.content()
    for rule in content.rules:
        rule.outcome = {"AA": "no_copies", "AG": "one_copy", "GG": "two_copies"}[
            rule.genotype
        ]
    for meaning in content.genotype_meanings:
        meaning.outcome = None
    found = results_by_name(entry_from(content))
    [reference] = found["counted_reference_allele"]
    assert reference.level == "warning" and "allele G" in reference.message


def test_committed_drafts_pass_the_checks() -> None:
    for path in sorted((ROOT / "curation" / "drafts").glob("*.json")):
        entry = TraitEntry.model_validate(json.loads(path.read_text(encoding="utf-8")))
        results = check_entry(entry, {}, [])
        errors = [
            r.message
            for r in results
            if r.level == "error" and r.name != "marker_unresolved"
        ]
        assert not errors, (path.name, errors)


def test_manual_entry_passes_the_fact_checks() -> None:
    path = ROOT / "data/catalog/manual/alcohol_flush.json"
    entry = TraitEntry.model_validate(json.loads(path.read_text(encoding="utf-8")))
    results = check_entry(entry, fakes.resolved())
    assert not has_errors(results), [r.message for r in results if r.level == "error"]
