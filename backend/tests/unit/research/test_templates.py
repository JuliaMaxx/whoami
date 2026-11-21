"""The template drafter: a valid, fully cited entry from the curator's
declared effect and the findings."""

import pytest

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
from backend.services.research.types import (
    CheckResult,
    Document,
    Effect,
    ResolvedMarker,
    Results,
    Seed,
)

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
        effect=Effect(
            rsid="rs4988235",
            allele="A",
            results=fakes.results(
                "Lactose intolerant", "Some lactase", "Digests lactose"
            ),
            pmid="11788828",
        ),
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
    assert (
        "one copy reads like two copies" in table.outcomes["one_copy"].headline_tooltip
    )
    assert table.outcomes["two_copies"].finding_ids == ["f1"]
    assert {key: outcome.label for key, outcome in table.outcomes.items()} == {
        "no_copies": "No flush",
        "one_copy": "Flushes",
        "two_copies": "Flushes",
        "unavailable": "Unavailable",
    }
    assert table.outcomes["two_copies"].headline == "Your result: Flushes."
    assert table.outcomes["no_copies"].headline == "Your result: No flush."
    assert table.outcomes["two_copies"].card_tooltip == (
        "Your rs671 genotype has two copies of the A allele. Educational, not "
        "medical advice."
    )
    [marker] = entry.markers
    assert {m.genotype: m.outcome for m in marker.genotype_meanings} == {
        "GG": "no_copies",
        "AG": "one_copy",
        "AA": "two_copies",
    }
    assert {m.genotype: (m.meaning, m.effect) for m in marker.genotype_meanings} == {
        "GG": ("No copy of the A allele: No flush.", "No flush"),
        "AG": ("One copy of the A allele: Flushes.", "Flushes"),
        "AA": ("Two copies of the A allele: Flushes.", "Flushes"),
    }
    assert marker.alleles == ["G", "A"] and marker.finding_ids == ["f1", "f2"]
    assert entry.texts.description.endswith(
        "what its ALDH2 marker shows."
    ), "one marker: singular verb"
    # No GWAS row and no papers given: the evidence rule says limited.
    assert entry.evidence_level == "limited"
    assert entry.evidence_rationale.startswith("Limited:")
    assert {"alcohol", "flush", "ALDH2", "rs671", "alcohol flushing"} <= set(
        entry.keywords
    )
    assert len(entry.limitations) >= 3
    assert entry.provenance == fakes.provenance()
    for slot, section in entry.sections():
        assert section.finding_ids, slot
    results = check_entry(
        entry, fakes.resolved(), fakes.documents(), effect=fakes.effect()
    )
    # Word-count targets are style warnings, deleted in Stage 6.
    assert not problems(results, "unused_finding"), problems(results, "unused_finding")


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
    assert "differently from both" in one_copy.headline_tooltip
    assert one_copy.headline == "Your result: Some lactase."
    context = entry.marker("rs182549")
    assert context is not None and context.alleles == ["C", "T"]
    assert [m.genotype for m in context.genotype_meanings] == ["CC", "CT", "TT"]
    assert all(m.outcome is None for m in context.genotype_meanings)
    assert "context" in context.summary and context.finding_ids == ["f2"]
    primary = entry.marker("rs4988235")
    assert primary is not None and primary.finding_ids == ["f1", "f3"]
    assert entry.texts.description.endswith("MCM6 markers show.")
    assert "Finnish families" in " ".join(entry.limitations)
    assert len(entry.texts.layers.technical) == 1, "one section, never continued"
    results = check_entry(entry, lactose_resolved())
    found = problems(results, "unused_finding")
    assert not found, found


def test_educational_when_no_effect_is_declared() -> None:
    """Findings no longer decide: f1 names allele A for the trait, but without
    a declaration the entry only explains."""
    entry = drafted(seed=fakes.seed().model_copy(update={"effect": None}))
    assert isinstance(entry.interpretation, Educational)
    [outcome] = entry.interpretation.outcomes.values()
    assert outcome.tone == "uncertain" and outcome.finding_ids == ["f1"]
    assert "not predicted" in outcome.headline
    assert all(m.outcome is None for m in entry.markers[0].genotype_meanings)
    assert entry.evidence_level == "limited"
    assert "No personal outcome is derived" in entry.texts.simple_summary
    assert "nothing is derived" in entry.texts.technical_summary
    results = check_entry(entry, fakes.resolved(), fakes.documents())
    assert not problems(results, "length_target"), problems(results, "length_target")


def test_plan_reads_the_declared_effect_on_the_forward_strand() -> None:
    resolved = lactose_resolved()
    declared = lactose_seed().effect
    assert declared is not None
    on_context = lactose_seed().model_copy(
        update={
            "effect": declared.model_copy(update={"rsid": "rs182549", "allele": "T"})
        }
    )
    support = Finding(
        id="f1",
        source_id="pmid_11788828",
        statement="The T allele of rs182549 went with lactase persistence.",
        locator="Results",
        support="supports",
        rsid="rs182549",
        allele="T",
    )
    plan = templates.plan_entry(on_context, resolved, LACTOSE_ALLELES, [support])
    assert plan.strategy == "decision_table" and plan.primary == "rs182549"
    assert plan.effect == {"rs4988235": "A", "rs182549": "T"}
    assert plan.inheritance == "unclear"
    assert plan.result(1).label == "Some lactase"
    assert [f.id for f in plan.support["rs182549"]] == ["f1"]
    assert plan.support["rs4988235"] == [], "only the deciding marker is cited"
    assert plan.genotypes("rs182549", LACTOSE_ALLELES) == ["CC", "CT", "TT"]
    assert plan.genotypes("rs4988235", LACTOSE_ALLELES) == ["GG", "AG", "AA"]
    # A reverse-strand declaration (A is the complement of T) counts the
    # forward letter.
    reverse = on_context.model_copy(
        update={
            "effect": declared.model_copy(update={"rsid": "rs182549", "allele": "A"})
        }
    )
    plan = templates.plan_entry(reverse, resolved, LACTOSE_ALLELES, [support])
    assert plan.effect["rs182549"] == "T" and plan.support["rs182549"] == [support]
    # Without a declaration, or with an unresolved declared marker: educational.
    bare = lactose_seed().model_copy(update={"effect": None})
    educational = templates.plan_entry(bare, resolved, LACTOSE_ALLELES, [support])
    assert educational.strategy == "educational"
    assert educational.primary == "rs4988235", "the first seed marker"
    only_one = {"rs182549": resolved["rs182549"]}
    plan = templates.plan_entry(
        lactose_seed(), only_one, {"rs182549": ["C", "T"]}, [support]
    )
    assert plan.strategy == "educational"
    assert templates.why_educational(lactose_seed(), only_one, LACTOSE_ALLELES) == [
        "educational: the declared marker rs4988235 was not resolved"
    ]
    [note] = templates.why_educational(bare, resolved, LACTOSE_ALLELES)
    assert "declares no effect" in note
    assert templates.why_educational(lactose_seed(), resolved, LACTOSE_ALLELES) == []


def test_the_tone_table_follows_the_reading_of_the_results() -> None:
    """The reading of one copy is worked out from the results (the five seeds'
    rows of the plan), never typed."""
    expected = {
        ("No flush", "Flushes", "Flushes"): (
            "dominant",
            ["less_likely", "likely", "likely"],
        ),
        ("Slow", "Slow", "Fast"): (
            "recessive",
            ["less_likely", "less_likely", "likely"],
        ),
        ("Darker eyes", "darker eyes", "Blue eyes"): (
            "recessive",
            ["less_likely", "less_likely", "likely"],
        ),
        ("Non-taster", "Medium taster", "Taster"): (
            "unclear",
            ["less_likely", "uncertain", "likely"],
        ),
    }
    keys = ("no_copies", "one_copy", "two_copies")
    for labels, (reading, tones) in expected.items():
        effect = fakes.effect().model_copy(update={"results": fakes.results(*labels)})
        assert effect.results is not None and effect.results.reading == reading
        seed = fakes.seed().model_copy(update={"effect": effect})
        plan = templates.plan_entry(
            seed, fakes.resolved(), ALDH2_ALLELES, fakes.findings()
        )
        assert plan.inheritance == reading
        assert [plan.tone(copies) for copies in (0, 1, 2)] == tones
        table = drafted(seed=seed).interpretation
        assert isinstance(table, DecisionTable)
        assert [table.outcomes[key].tone for key in keys] == tones
        assert [table.outcomes[key].label for key in keys] == list(labels)
        results = check_entry(drafted(seed=seed), fakes.resolved(), effect=effect)
        assert not has_errors(results), (labels, problems(results))


def test_the_same_result_for_no_copies_and_two_copies_is_refused() -> None:
    with pytest.raises(ValueError, match="same result"):
        fakes.results("Fast", "Slow", "fast")
    with pytest.raises(ValueError, match="no digits"):
        fakes.results("Slow", "Slow", "Fast 2")
    with pytest.raises(ValueError):
        fakes.results("Slow", "Slow", "A" * 25)


def test_the_curators_headline_is_used_and_shapes_the_meaning() -> None:
    results = Results.model_validate(
        {
            "no_copies": {"label": "Slow"},
            "one_copy": {"label": "Slow"},
            "two_copies": {
                "label": "Fast",
                "headline": "You probably break down caffeine quickly",
            },
        }
    )
    effect = fakes.effect().model_copy(update={"results": results})
    entry = drafted(seed=fakes.seed().model_copy(update={"effect": effect}))
    table = entry.interpretation
    assert isinstance(table, DecisionTable)
    assert table.outcomes["two_copies"].headline == (
        "You probably break down caffeine quickly"
    )
    meanings = {m.genotype: m.meaning for m in entry.markers[0].genotype_meanings}
    assert meanings["AA"] == (
        "Two copies of the A allele: You probably break down caffeine quickly."
    )
    assert meanings["AG"] == "One copy of the A allele: Slow."


def test_drafting_refuses_an_effect_without_results() -> None:
    old = Effect(
        rsid="rs671",
        allele="A",
        means="flush after drinking alcohol",
        inheritance="dominant",
        pmid="2562960",
    )
    assert old.results is None, "an old effect still loads"
    seed = fakes.seed().model_copy(update={"effect": old})
    with pytest.raises(ValueError, match="enter a result for each genotype"):
        templates.plan_entry(seed, fakes.resolved(), ALDH2_ALLELES, fakes.findings())


def test_the_declaration_becomes_a_cited_supporting_finding() -> None:
    finding = templates.declared_finding(fakes.effect(), "f9", fakes.sources())
    assert finding is not None
    assert finding.statement == (
        "Curator-declared effect: allele A of rs671; no copies: No flush, one "
        "copy: Flushes, two copies: Flushes."
    )
    assert (finding.support, finding.source_id, finding.locator) == (
        "supports",
        "pmid_2562960",
        "Curator declaration",
    )
    assert (finding.rsid, finding.allele) == ("rs671", "A")
    assert templates.declared_finding(fakes.effect(), "f9", fakes.sources()[:1]) is None
    plan = templates.plan_entry(
        fakes.seed(), fakes.resolved(), ALDH2_ALLELES, [*fakes.findings(), finding]
    )
    assert [f.id for f in plan.support["rs671"]] == ["f9", "f1"], "declaration first"


def paper(pmid: str, title: str, authors: str = "Smith A, Jones B, Lee C.") -> Document:
    return Document(
        id=f"pmid-{pmid}",
        pmid=pmid,
        title=title,
        authors=authors,
        year="2020",
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        origin="search",
    )


def test_evidence_level_from_a_gwas_hit_or_two_papers() -> None:
    """Strong: a genome-wide GWAS row of the deciding marker for the trait;
    moderate: two papers naming the marker (or its gene) and a trait word;
    limited: less. A failed GWAS lookup leaves the papers to decide."""
    seed, resolved = fakes.seed(), fakes.resolved()
    plan = templates.plan_entry(seed, resolved, ALDH2_ALLELES, fakes.findings())
    study = Source(
        id="gwas_GCST1",
        name="GWAS Catalog study GCST1",
        url="https://www.ebi.ac.uk/gwas/studies/GCST1",
        reference="NHGRI-EBI GWAS Catalog, study GCST1",
        notes="Associations reported for Alcohol flushing.",
    )
    hit = Finding(
        id="f3",
        source_id="gwas_GCST1",
        statement="In the GWAS Catalog, the A allele of rs671 is associated with "
        "Alcohol flushing (p = 1e-30).",
        locator="GWAS Catalog association 7, study GCST1",
        support="supports",
        rsid="rs671",
        allele="A",
        phenotype="Alcohol flushing",
    )
    sources = [*fakes.sources(), study]
    level, note = templates.evidence(
        seed, plan, resolved, [*fakes.findings(), hit], sources
    )
    assert level == "strong" and "GCST1" in note and "Alcohol flushing" in note
    other = hit.model_copy(update={"support": "context", "phenotype": "Gout"})
    papers = [
        paper("1", "ALDH2 rs671 and alcohol flushing in Japan"),
        paper("2", "Facial flushing after alcohol and ALDH2", "Kim D."),
        paper("3", "rs671 and gout", "Wu E."),  # no trait word
        paper("4", "Alcohol flushing questionnaires", "Ng F."),  # no marker
    ]
    level, note = templates.evidence(
        seed, plan, resolved, [*fakes.findings(), other], sources, papers
    )
    assert level == "moderate" and "2 papers" in note
    assert "among them" not in note, "papers the entry does not cite are not named"
    cites_kim = other.model_copy(update={"id": "f4", "source_id": "pmid_2"})
    _, note = templates.evidence(
        seed, plan, resolved, [*fakes.findings(), cites_kim], sources, papers
    )
    assert "among them Kim 2020" in note and "Smith" not in note
    level, _ = templates.evidence(
        seed, plan, resolved, fakes.findings(), sources, papers[1:]
    )
    assert level == "limited"
    level, note = templates.evidence(
        seed, plan, resolved, fakes.findings(), sources, papers, gwas_failed=True
    )
    assert level == "moderate" and "lookup failed" in note
    entry = drafted(sources=sources, findings=[*fakes.findings(), hit])
    assert entry.evidence_level == "strong", "the drafter applies the same rule"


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
    assert "this trait" in entry.interpretation.outcomes["no_copies"].outcome_summary
    assert not has_errors(check_entry(entry, fakes.resolved()))


def test_a_finding_naming_the_other_allele_never_inverts_the_table() -> None:
    """Review probe: "G allele, higher alcohol consumption" must not make G the
    counted allele of the alcohol flush reaction table; it is only flagged."""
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
    both = [consumption, *fakes.findings()]
    plan = templates.plan_entry(fakes.seed(), fakes.resolved(), ALDH2_ALLELES, both)
    assert plan.effect["rs671"] == "A"
    assert [f.id for f in plan.support["rs671"]] == ["f1"]
    entry = drafted(findings=both)
    results = check_entry(entry, fakes.resolved(), effect=fakes.effect())
    [warning] = [r for r in results if r.name == "effect_disagreement"]
    assert warning.level == "warning" and warning.message.startswith("f9 may disagree")


def test_a_finding_about_the_opposite_phenotype_keeps_the_entry_educational() -> None:
    """ "G allele associated with lactose intolerance" must not make GG "likely"
    for lactose digestion ability."""
    lactose = lactose_seed().model_copy(
        update={"synonyms": ["lactose intolerance", "lactase persistence"]}
    )
    lactose = lactose.model_copy(update={"effect": None})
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
    assert "nothing is derived" in entry.texts.technical_summary
    results = check_entry(entry, lactose_resolved())
    assert not problems(results), problems(results)


def test_template_summaries_name_no_quantity_beyond_two() -> None:
    """The summaries follow the outcome rule now: three markers are "several".
    Findings that are only context still give a table when an effect is declared."""
    resolved = {**lactose_resolved(), **fakes.resolved()}
    alleles: dict[str, list[Allele]] = {**LACTOSE_ALLELES, **ALDH2_ALLELES}
    context = [f.model_copy(update={"support": "context"}) for f in lactose_findings()]
    for seed in (lactose_seed(), lactose_seed().model_copy(update={"effect": None})):
        entry = templates.draft_entry(
            seed,
            resolved,
            alleles,
            [*lactose_sources(), *fakes.sources()],
            context,
            provenance=fakes.provenance(),
        )
        results = check_entry(entry, resolved)
        assert not has_errors(results), [r.message for r in results]
    assert "explains several markers" in entry.texts.model_limit_summary


def test_the_declaration_names_the_counted_letter_and_is_not_evidence() -> None:
    reverse = fakes.effect().model_copy(update={"allele": "T"})  # complement of A
    finding = templates.declared_finding(reverse, "f9", fakes.sources(), ["G", "A"])
    assert finding is not None and finding.allele == "A"
    assert "allele A of rs671 (declared as T, the reverse strand)" in (
        finding.statement
    )
    # A source that carries the PMID under another id (a GWAS study page).
    study = fakes.sources()[1].model_copy(update={"id": "gwas_GCST1"})
    found = templates.declared_finding(fakes.effect(), "f9", [study])
    assert found is not None and found.source_id == "gwas_GCST1"
    alone = templates.declared_finding(fakes.effect(), "f9", fakes.sources())
    assert alone is not None
    entry = drafted(findings=[fakes.findings()[1], alone])
    assert isinstance(entry.interpretation, DecisionTable)
    assert entry.evidence_level == "limited", "the declaration is no evidence"


def test_template_paragraphs_never_quote_the_curators_declaration() -> None:
    declared = templates.declared_finding(fakes.effect(), "f9", fakes.sources())
    assert declared is not None
    entry = drafted(findings=[*fakes.findings(), declared])
    bodies = " ".join(section.body for _, section in entry.sections())
    assert "Curator-declared" not in bodies
    assert "f9" in entry.interpretation.outcomes["two_copies"].finding_ids
