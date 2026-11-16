"""The template drafter: a valid, fully cited entry from the findings alone."""

from backend.models.trait import (
    UNAVAILABLE,
    Allele,
    DecisionTable,
    Educational,
    Finding,
    Placement,
    Source,
    TraitEntry,
)
from backend.services.research import templates
from backend.services.research.checks import check_entry, has_errors, strip_identifiers
from backend.services.research.types import CheckResult, ResolvedMarker, Seed

from . import fakes

LACTOSE_ALLELES: dict[str, list[Allele]] = {
    "rs4988235": ["G", "A"],
    "rs182549": ["C", "T"],
}
ALDH2_ALLELES: dict[str, list[Allele]] = {"rs671": ["G", "A"]}


def drafted(
    seed: Seed | None = None,
    sources: list[Source] | None = None,
    findings: list[Finding] | None = None,
) -> TraitEntry:
    return templates.draft_entry(
        seed or fakes.seed(),
        fakes.resolved(),
        {"rs671": ["G", "A"]},
        sources or fakes.sources(),
        findings or fakes.findings(),
        provenance=fakes.provenance(),
    )


def problems(results: list[CheckResult], *warnings: str) -> list[str]:
    """Every error, plus the warnings named."""
    return [
        f"{result.name}: {result.message}"
        for result in results
        if result.level == "error" or result.name in warnings
    ]


def lactose_seed() -> Seed:
    return Seed(
        trait_id="lactose_intolerance",
        name="Lactose Digestion Ability",
        category="nutrition",
        synonyms=["lactase persistence"],
        keywords=["lactose", "lactase", "MCM6"],
        rsids=["rs4988235", "rs182549"],
        pmids=["11788828"],
    )


def lactose_resolved() -> dict[str, ResolvedMarker]:
    return {
        "rs4988235": ResolvedMarker(
            rsid="rs4988235",
            gene="MCM6",
            reference_allele="G",
            alleles=["G", "A", "C", "T"],
            placements=[
                Placement(genome_build="GRCh37", chromosome="2", position=136608646),
                Placement(genome_build="GRCh38", chromosome="2", position=135851076),
            ],
            url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/4988235",
        ),
        "rs182549": ResolvedMarker(
            rsid="rs182549",
            gene="MCM6",
            reference_allele="C",
            alleles=["C", "T"],
            placements=[
                Placement(genome_build="GRCh37", chromosome="2", position=136616754),
                Placement(genome_build="GRCh38", chromosome="2", position=135859184),
            ],
            url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/182549",
        ),
    }


def lactose_sources() -> list[Source]:
    return [
        Source(
            id="dbsnp_rs4988235",
            name="dbSNP rs4988235",
            url="https://www.ncbi.nlm.nih.gov/snp/rs4988235",
            reference="NCBI dbSNP, RefSNP rs4988235",
            notes="Placements and alleles of the marker.",
        ),
        Source(
            id="pmid_11788828",
            name="Enattah et al. 2002",
            url="https://pubmed.ncbi.nlm.nih.gov/11788828/",
            reference="Nature Genetics 30(2):233-237",
            notes="Variant upstream of LCT associated with adult-type hypolactasia.",
            pmid="11788828",
        ),
    ]


def lactose_findings() -> list[Finding]:
    return [
        Finding(
            id="f1",
            source_id="pmid_11788828",
            statement="The variant at position -13910 upstream of LCT was completely "
            "associated with adult-type hypolactasia in Finnish families; the "
            "forward-strand A allele of rs4988235 went with lactase persistence.",
            locator="Abstract",
            support="supports",
            rsid="rs4988235",
            allele="A",
            phenotype="lactase persistence",
            population="Finnish families",
        ),
        Finding(
            id="f2",
            source_id="pmid_11788828",
            statement="A second variant, rs182549 at position -22018, was in strong "
            "linkage disequilibrium with the -13910 variant in the same families.",
            locator="Results",
            support="context",
            rsid="rs182549",
        ),
        Finding(
            id="f3",
            source_id="dbsnp_rs4988235",
            statement="rs4988235 lies in an intron of MCM6, upstream of LCT, on "
            "chromosome 2.",
            locator="RefSNP record",
            support="context",
            rsid="rs4988235",
        ),
    ]


def test_fakes_input_gives_a_dominant_single_marker_decision_table() -> None:
    entry = drafted()
    table = entry.interpretation
    assert isinstance(table, DecisionTable) and table.primary_marker == "rs671"
    assert {rule.genotype: rule.outcome for rule in table.rules} == {
        "GG": "no_copies",
        "AG": "one_copy",
        "AA": "two_copies",
    }
    assert {key: outcome.tone for key, outcome in table.outcomes.items()} == {
        "no_copies": "less_likely",
        "one_copy": "likely",  # the supporting statement says "dominantly"
        "two_copies": "likely",
        "unavailable": "uncertain",
    }
    assert "dominant" in table.outcomes["one_copy"].outcome_summary
    assert table.outcomes["two_copies"].finding_ids == ["f1"]
    [marker] = entry.markers
    assert {m.genotype: m.outcome for m in marker.genotype_meanings} == {
        "GG": "no_copies",
        "AG": "one_copy",
        "AA": "two_copies",
    }
    assert marker.alleles == ["G", "A"] and marker.finding_ids == ["f1", "f2"]
    assert entry.evidence_level == "moderate"
    assert "Crabb et al. 1989" in entry.evidence_rationale
    assert {"alcohol", "flush", "ALDH2", "rs671", "alcohol flushing"} <= set(
        entry.keywords
    )
    assert len(entry.limitations) >= 3
    assert entry.provenance == fakes.provenance()
    for slot, section in entry.sections():
        assert section.finding_ids, slot
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not problems(results, "length_target", "unused_finding"), problems(
        results, "length_target", "unused_finding"
    )


def test_two_marker_lactose_like_input_passes_the_checks() -> None:
    entry = templates.draft_entry(
        lactose_seed(),
        lactose_resolved(),
        LACTOSE_ALLELES,
        lactose_sources(),
        lactose_findings(),
        provenance=fakes.provenance(),
    )
    table = entry.interpretation
    assert isinstance(table, DecisionTable) and table.primary_marker == "rs4988235"
    assert table.outcome_for("GG") == "no_copies"
    assert table.outcome_for("AG") == "one_copy"
    assert table.outcome_for("AA") == "two_copies"
    one_copy = table.outcomes["one_copy"]
    assert one_copy.tone == "uncertain"
    assert "do not settle whether one copy is enough" in one_copy.headline_tooltip
    context = entry.marker("rs182549")
    assert context is not None and context.alleles == ["C", "T"]
    assert [m.genotype for m in context.genotype_meanings] == ["CC", "CT", "TT"]
    assert all(m.outcome is None for m in context.genotype_meanings)
    assert "context" in context.summary and context.finding_ids == ["f2"]
    primary = entry.marker("rs4988235")
    assert primary is not None and primary.finding_ids == ["f1", "f3"]
    assert "MCM6 markers" in entry.texts.description
    assert "Finnish families" in " ".join(entry.limitations)
    assert len(entry.texts.layers.technical) == 1, "one section, never continued"
    results = check_entry(entry, lactose_resolved())
    assert not problems(results, "length_target", "unused_finding"), problems(
        results, "length_target", "unused_finding"
    )


def test_educational_when_no_supporting_finding_names_an_allele() -> None:
    findings = fakes.findings()
    findings[0] = findings[0].model_copy(update={"allele": None})
    entry = drafted(findings=findings)
    assert isinstance(entry.interpretation, Educational)
    [outcome] = entry.interpretation.outcomes.values()
    # f1 still supports (it names no allele); f2 is context and stays in the
    # evidence list, so the outcome rests on f1 alone
    assert outcome.tone == "uncertain" and outcome.finding_ids == ["f1"]
    assert "not predicted" in outcome.headline
    assert all(m.outcome is None for m in entry.markers[0].genotype_meanings)
    assert entry.evidence_level == "limited"
    assert "No personal outcome is derived" in entry.texts.simple_summary
    assert "nothing is derived" in entry.texts.technical_summary
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not problems(results, "length_target"), problems(results, "length_target")


def test_plan_prefers_a_supported_seed_marker_on_the_forward_strand() -> None:
    seed, resolved = lactose_seed(), lactose_resolved()
    support = Finding(
        id="f1",
        source_id="pmid_11788828",
        statement="The T allele of rs182549 went with lactase persistence.",
        locator="Results",
        support="supports",
        rsid="rs182549",
        allele="T",
        phenotype="lactase persistence",
    )
    context = lactose_findings()[2]
    plan = templates.plan_entry(seed, resolved, LACTOSE_ALLELES, [context, support])
    assert plan.strategy == "decision_table" and plan.primary == "rs182549"
    assert plan.effect == {"rs4988235": "A", "rs182549": "T"} and not plan.dominant
    assert plan.genotypes("rs182549", LACTOSE_ALLELES) == ["CC", "CT", "TT"]
    assert plan.genotypes("rs4988235", LACTOSE_ALLELES) == ["GG", "AG", "AA"]
    # A reverse-strand report (A is the complement of T) counts the forward letter.
    flipped = support.model_copy(update={"allele": "A"})
    assert (
        templates.plan_entry(seed, resolved, LACTOSE_ALLELES, [flipped]).effect[
            "rs182549"
        ]
        == "T"
    )
    educational = templates.plan_entry(seed, resolved, LACTOSE_ALLELES, [context])
    assert educational.strategy == "educational"
    assert educational.primary == "rs4988235", "the first seed marker"


def test_evidence_level_counts_the_supporting_sources() -> None:
    sources = [
        *fakes.sources(),
        Source(
            id="pmid_37875790",
            name="Cho et al. 2023",
            url="https://pubmed.ncbi.nlm.nih.gov/37875790/",
            reference="BMC Genomics 24:638",
            notes="GWAS of self-reported flushing.",
            pmid="37875790",
        ),
    ]
    findings = [
        *fakes.findings(),
        Finding(
            id="f3",
            source_id="pmid_37875790",
            statement="rs671 was the lead signal for self-reported flushing.",
            locator="Table 1",
            support="supports",
            rsid="rs671",
            allele="A",
            phenotype="Alcohol flushing",
            population="Chinese and Korean men",
        ),
    ]
    entry = drafted(sources=sources, findings=findings)
    assert entry.evidence_level == "strong"
    assert "two included sources" in entry.evidence_rationale
    assert "Cho et al. 2023" in entry.evidence_rationale
    assert "Chinese and Korean men" in " ".join(entry.limitations)
    outcome = entry.interpretation.outcomes["one_copy"]
    assert outcome.finding_ids == ["f1", "f3"]
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not problems(results, "unused_finding"), problems(results, "unused_finding")


def test_many_findings_give_one_section_per_layer_and_cite_only_evidence() -> None:
    """Review finding (caffeine runs): forty findings from unrelated papers
    became eleven "Evidence in detail (continued)" sections. A layer is one
    section; public texts cite the markers' evidence, other findings stay in the
    evidence list."""
    findings = [
        *fakes.findings(),
        *(
            Finding(
                id=f"f{number}",
                source_id="pmid_2562960",
                statement=f"Statement number {number} about the included liver "
                "samples and their enzyme activity measurements.",
                locator=f"Table {number}",
                support="context",
                rsid="rs671",
            )
            for number in range(3, 10)
        ),
        Finding(
            id="f10",
            source_id="pmid_2562960",
            statement="Broilers with a high body weight had more xanthosine.",
            locator="Abstract",
            support="context",
        ),
    ]
    entry = drafted(findings=findings)
    sections = [section for _, section in entry.sections()]
    assert all("(continued)" not in section.title for section in sections)
    assert len(entry.texts.layers.technical) == 1
    assert len(entry.texts.research_spotlight) == 1
    in_sections = {i for section in sections for i in section.finding_ids}
    assert in_sections == {"f1"}, "only the supporting finding is cited in texts"
    assert "curator" not in " ".join(section.body for section in sections)
    assert "f10" in {finding.id for finding in entry.evidence.findings}
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not has_errors(results), problems(results)


def test_outcome_texts_avoid_numbers_even_when_the_trait_name_has_one() -> None:
    entry = drafted(seed=fakes.seed().model_copy(update={"name": "Flush Study 2"}))
    for key, outcome in entry.interpretation.outcomes.items():
        if key == UNAVAILABLE:
            continue  # written by assemble_entry and exempt from the check
        for text in (
            outcome.headline,
            outcome.headline_tooltip,
            outcome.card_tooltip,
            outcome.outcome_summary,
        ):
            assert not any(char.isdigit() for char in strip_identifiers(text)), text
    assert "this trait" in entry.interpretation.outcomes["no_copies"].card_tooltip
    assert not has_errors(check_entry(entry, fakes.resolved()))


def test_phenotype_must_be_the_trait_to_set_the_direction() -> None:
    lactose = lactose_seed().model_copy(
        update={"synonyms": ["lactose intolerance", "lactase persistence"]}
    )
    assert templates.phenotype_matches("Lactase persistence", lactose)
    assert templates.phenotype_matches("lactose digestion", lactose)
    assert not templates.phenotype_matches("lactose intolerance", lactose)
    assert not templates.phenotype_matches("adult-type hypolactasia", lactose)
    assert not templates.phenotype_matches("milk consumption", lactose)
    assert not templates.phenotype_matches(None, lactose)
    assert templates.phenotype_matches("Alcohol flushing", fakes.seed())
    assert templates.phenotype_matches("alcohol flush reaction in adults", fakes.seed())
    assert not templates.phenotype_matches("allergic reaction", fakes.seed())
    # review probe: one shared word ("alcohol") is not the trait
    assert not templates.phenotype_matches("alcohol consumption", fakes.seed())
    assert not templates.phenotype_matches("alcohol dependence", fakes.seed())
    assert not templates.phenotype_matches("alcohol sensitivity", fakes.seed())


def test_a_finding_about_another_alcohol_phenotype_cannot_invert_the_table() -> None:
    """Review probe: "G allele, higher alcohol consumption" must not make G the
    counted allele of the alcohol flush reaction table."""
    consumption = Finding(
        id="f9",
        source_id="pmid_2562960",
        statement="The rs671 G allele was associated with higher alcohol consumption.",
        locator="Abstract",
        support="supports",
        rsid="rs671",
        allele="G",
        phenotype="alcohol consumption",
        quote="carriers of the rs671 G>A variant drank less alcohol per week",
    )
    plan = templates.plan_entry(
        fakes.seed(), fakes.resolved(), ALDH2_ALLELES, [consumption]
    )
    assert plan.strategy == "educational"
    both = [consumption, *fakes.findings()]
    plan = templates.plan_entry(fakes.seed(), fakes.resolved(), ALDH2_ALLELES, both)
    assert plan.effect["rs671"] == "A"
    assert [f.id for f in plan.support["rs671"]] == ["f1"]


def test_only_the_word_dominant_makes_one_copy_count() -> None:
    assert templates.says_dominant("The inactive allele behaves dominantly.")
    assert templates.says_dominant("The A allele is dominant for flushing.")
    for statement in (
        "The A allele is predominantly found in East Asians.",
        "The A allele acts in a codominant manner for flushing.",
        "The A allele acts in a co-dominant manner for flushing.",
        "The effect is semi-dominant.",
        "The A allele is not dominant for flushing.",
        "The effect is incompletely dominant.",
        "The allele is recessive, not dominant.",
    ):
        assert not templates.says_dominant(statement), statement
    flushing = fakes.findings()[0].model_copy(
        update={"statement": "The A allele is predominantly found in East Asians."}
    )
    plan = templates.plan_entry(
        fakes.seed(), fakes.resolved(), ALDH2_ALLELES, [flushing]
    )
    assert plan.strategy == "decision_table" and not plan.dominant


def test_a_finding_about_the_opposite_phenotype_keeps_the_entry_educational() -> None:
    """ "G allele associated with lactose intolerance" must not make GG "likely"
    for lactose digestion ability."""
    lactose = lactose_seed().model_copy(
        update={"synonyms": ["lactose intolerance", "lactase persistence"]}
    )
    findings = lactose_findings()
    findings[0] = findings[0].model_copy(
        update={"allele": "G", "phenotype": "lactose intolerance"}
    )
    plan = templates.plan_entry(lactose, lactose_resolved(), LACTOSE_ALLELES, findings)
    assert plan.strategy == "educational" and not any(plan.support.values())
    entry = templates.draft_entry(
        lactose,
        lactose_resolved(),
        LACTOSE_ALLELES,
        lactose_sources(),
        findings,
        provenance=fakes.provenance(),
    )
    assert isinstance(entry.interpretation, Educational)
    genetic = " ".join(section.body for section in entry.texts.layers.genetic)
    assert "stays unavailable" not in genetic
    assert 22 <= len(entry.texts.technical_summary.split()) <= 24
    results = check_entry(entry, lactose_resolved())
    assert not problems(results, "length_target"), problems(results, "length_target")


def test_technical_summary_meets_its_length_target() -> None:
    entry = templates.draft_entry(
        lactose_seed(),
        lactose_resolved(),
        LACTOSE_ALLELES,
        lactose_sources(),
        lactose_findings(),
        provenance=fakes.provenance(),
    )
    assert isinstance(entry.interpretation, DecisionTable)
    assert 22 <= len(entry.texts.technical_summary.split()) <= 24
    assert 22 <= len(drafted().texts.technical_summary.split()) <= 24


def test_only_supporting_findings_choose_the_studied_allele() -> None:
    from backend.services.research.run import literature_allele

    context = lactose_findings()[1].model_copy(update={"allele": "T"})
    assert literature_allele("rs182549", [context], lactose_seed()) is None
    against = context.model_copy(update={"support": "contradicts"})
    assert literature_allele("rs182549", [against], lactose_seed()) is None
    other = context.model_copy(
        update={"support": "supports", "allele": "C", "phenotype": "milk intake"}
    )
    trait = context.model_copy(
        update={"support": "supports", "phenotype": "lactase persistence"}
    )
    assert literature_allele("rs182549", [other, trait], lactose_seed()) == "T"
    assert literature_allele("rs182549", [other], lactose_seed()) == "C"


def test_template_summaries_name_no_quantity_beyond_two() -> None:
    """The summaries follow the outcome rule now: three markers are "several"."""
    resolved = {**lactose_resolved(), **fakes.resolved()}
    alleles: dict[str, list[Allele]] = {**LACTOSE_ALLELES, **ALDH2_ALLELES}
    context = [f.model_copy(update={"support": "context"}) for f in lactose_findings()]
    for findings in (lactose_findings(), context):
        entry = templates.draft_entry(
            lactose_seed(),
            resolved,
            alleles,
            [*lactose_sources(), *fakes.sources()],
            findings,
            provenance=fakes.provenance(),
        )
        results = check_entry(entry, resolved)
        assert not has_errors(results), [r.message for r in results]
    assert "explains several markers" in entry.texts.model_limit_summary
