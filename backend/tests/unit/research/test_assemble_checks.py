"""Allele orientation, assembly into a valid entry, and the automatic checks."""

import json
from pathlib import Path

import pytest

from backend.models.trait import Placement, TraitEntry
from backend.services.research.assemble import assemble_entry, studied_alleles
from backend.services.research.checks import check_entry, has_errors
from backend.services.research.types import ResolvedMarker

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


def test_manual_entry_passes_the_fact_checks() -> None:
    path = ROOT / "data/catalog/manual/alcohol_flush.json"
    entry = TraitEntry.model_validate(json.loads(path.read_text(encoding="utf-8")))
    results = check_entry(entry, fakes.resolved())
    assert not has_errors(results), [r.message for r in results if r.level == "error"]
