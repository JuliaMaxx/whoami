"""Which papers the model reads and which of its findings count as evidence.

Each case comes from the caffeine runs: off-topic papers read before the
marker's own, a rats study counted as supporting rs762551, a quote dropped for
its quotation marks, "slow metabolism" taken as the trait's direction, and the
A/A-genotype and star-allele evidence the rules could not read."""

from typing import Any

from backend.models.trait import Allele, Finding, Placement
from backend.services.research.checks import normalize_text
from backend.services.research.findings import (
    llm_findings,
    model_finding,
    paper_source,
    quote_names,
    relevance,
)
from backend.services.research.phenotype import about_trait, names_trait
from backend.services.research.templates import plan_entry, why_educational
from backend.services.research.types import (
    Acquisition,
    Document,
    ResolvedMarker,
    Seed,
)

from . import fakes
from .test_findings import PROMPTS


def caffeine_seed(**extra: Any) -> Seed:
    return Seed(
        trait_id="caffeine_metabolism",
        name="Caffeine Processing Speed",
        category="nutrition",
        synonyms=["caffeine metabolism", "caffeine processing"],
        keywords=["caffeine", "coffee", "CYP1A2"],
        rsids=["rs762551"],
        **extra,
    )


def caffeine_resolved() -> dict[str, ResolvedMarker]:
    return {
        "rs762551": ResolvedMarker(
            rsid="rs762551",
            gene="CYP1A2",
            reference_allele="C",
            alleles=["C", "A"],
            placements=[
                Placement(genome_build="GRCh37", chromosome="15", position=75041917),
                Placement(genome_build="GRCh38", chromosome="15", position=74749576),
            ],
            url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/762551",
        )
    }


def document(pmid: str, title: str, abstract: str, origin: str = "search") -> Document:
    return Document(
        id=f"pmid-{pmid}",
        pmid=pmid,
        title=title,
        abstract=abstract,
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        origin=origin,  # type: ignore[arg-type]
    )


def read(
    item: dict[str, Any], paper: Document, seed: Seed | None = None
) -> tuple[Finding | None, Acquisition]:
    acquired = Acquisition()
    finding = model_finding(
        item,
        "f9",
        f"pmid_{paper.pmid}",
        paper,
        paper.abstract,
        caffeine_resolved(),
        acquired,
        seed=seed or caffeine_seed(),
    )
    return finding, acquired


SACHSE = document(
    "10233211",
    "Functional significance of a C-->A polymorphism in intron 1 of the "
    "cytochrome P450 CYP1A2 gene tested with caffeine.",
    "The A/A genotype, which may represent a CYP1A2 high inducibility genotype, "
    "may either be a direct cause of increased caffeine metabolism in smokers. "
    'Individuals who are homozygous for the CYP1A2*1A allele are "rapid" '
    'caffeine metabolizers, whereas carriers of the variant CYP1A2*1F are "slow" '
    "caffeine metabolizers.",
    origin="seed",
)
RATS = document(
    "41710290",
    "Metabolomic insights into reprogrammed caffeine metabolism in the hippocampus",
    "Metabolomics analysis revealed significant hippocampal changes, particularly "
    "reduced caffeine metabolism, under myofascial pain in rats.",
)


def test_only_papers_about_a_marker_are_read_rsid_hits_first() -> None:
    seed, resolved = caffeine_seed(), caffeine_resolved()
    broilers = document(
        "41654875",
        "Liver-muscle metabolic crosstalk in broilers",
        "Hepatic CYP1A2-driven caffeine metabolism elevates circulating xanthosine.",
    )
    gene = document(
        "1", "Coffee and CYP1A2", "A CYP1A2 polymorphism and coffee intake in adults."
    )
    rsid = document("2", "rs762551 and caffeine", "The rs762551 AA genotype was ...")
    assert relevance(RATS, seed, resolved) is None
    assert relevance(broilers, seed, resolved) is None, "gene, but no variant word"
    assert relevance(gene, seed, resolved) == 1
    assert relevance(rsid, seed, resolved) == 0

    papers = [SACHSE, RATS, broilers, gene, rsid]
    acquired = Acquisition(documents=papers)
    transport = fakes.FakeTransport([(200, {"findings": []})] * 5)
    llm_findings(
        seed,
        acquired,
        resolved,
        [paper_source(paper) for paper in papers],
        [],
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
    )
    asked = [request["messages"][1]["content"] for request in transport.requests]
    assert len(asked) == 3, "the rats and broiler papers are never sent"
    assert "PMID 10233211" in asked[0], "the seed paper first"
    assert "(PMID 2)" in asked[1] and "(PMID 1)" in asked[2], "rsID hit before gene"
    assert any("skipped 2 of 4" in w for w in acquired.warnings)


def test_a_study_of_another_trait_or_without_the_marker_is_context() -> None:
    """The evidence note counted a rats study, broilers and a mood study as
    included studies supporting rs762551."""
    rats, acquired = read(
        {
            "statement": "Caffeine metabolism was reduced.",
            "quote": "Metabolomics analysis revealed significant hippocampal "
            "changes, particularly reduced caffeine metabolism",
            "support": "supports",
            "rsid": "rs762551",
            "phenotype": "caffeine metabolism",
        },
        RATS,
    )
    assert rats is not None and (rats.support, rats.rsid) == ("context", None)
    assert any("removed from a model finding" in w for w in acquired.warnings)
    no_marker, acquired = read(
        {
            "statement": "Coffee went with mood.",
            "quote": "Metabolomics analysis revealed significant hippocampal "
            "changes, particularly reduced caffeine metabolism",
            "support": "supports",
            "phenotype": "caffeine metabolism",
        },
        RATS,
    )
    assert no_marker is not None and no_marker.support == "context"
    assert any("names no listed marker" in w for w in acquired.warnings)


def test_a_quote_with_other_quotation_marks_is_still_verbatim() -> None:
    quote = (
        "Individuals who are homozygous for the CYP1A2*1A allele are 'rapid' "
        "caffeine metabolizers"
    )
    assert normalize_text(quote) in normalize_text(SACHSE.abstract)
    assert normalize_text("“rapid”") == normalize_text('"rapid"')
    finding, acquired = read(
        {"statement": "Homozygotes are rapid.", "quote": quote, "support": "context"},
        SACHSE,
    )
    assert finding is not None and not acquired.warnings


def test_direction_words_must_be_declared_by_the_term() -> None:
    name, synonyms = "Caffeine Processing Speed", ["caffeine metabolism"]
    assert not names_trait("slow caffeine metabolism", name, synonyms)
    assert not names_trait("rapid caffeine metabolism", name, synonyms)
    assert names_trait("caffeine metabolism", name, synonyms)
    declared = [*synonyms, "rapid caffeine metabolizer", "high inducibility"]
    assert names_trait("rapid caffeine metabolizers", name, declared), "plural folded"
    assert names_trait("CYP1A2 high inducibility", name, declared)
    assert not names_trait("slow caffeine metabolizers", name, declared)
    assert about_trait("slow caffeine metabolism", name, synonyms), "still about it"
    # the existing negation rule is unchanged
    assert not names_trait("lactose intolerance", "Lactose Digestion Ability", [])


def test_a_homozygous_genotype_sets_the_allele_of_a_supporting_finding() -> None:
    quote = (
        "The A/A genotype, which may represent a CYP1A2 high inducibility genotype, "
        "may either be a direct cause of increased caffeine metabolism"
    )
    assert quote_names(quote, "rs762551", "A", caffeine_resolved()) == "A"
    assert (
        quote_names(
            "CYP1A2 C/A genotype was common", "rs762551", "A", caffeine_resolved()
        )
        is None
    )
    finding, acquired = read(
        {
            "statement": "A/A goes with high inducibility.",
            "quote": quote,
            "support": "supports",
            "rsid": "rs762551",
            "phenotype": "CYP1A2 high inducibility",
        },
        SACHSE,
        # the quote also says "increased caffeine metabolism": a direction the
        # curator declares as the trait's own, or the allele is not counted
        caffeine_seed(
            phenotype_terms=["high inducibility", "increased caffeine metabolism"]
        ),
    )
    assert finding is not None
    assert (finding.support, finding.allele) == ("supports", "A")
    assert any("homozygous genotype" in w for w in acquired.warnings)
    # without the declared term the phenotype is not the trait: context
    undeclared, _ = read(
        {
            "statement": "A/A goes with high inducibility.",
            "quote": quote,
            "support": "supports",
            "rsid": "rs762551",
            "phenotype": "CYP1A2 high inducibility",
        },
        SACHSE,
    )
    assert undeclared is not None and undeclared.support == "context"


def test_a_star_allele_name_is_not_a_base() -> None:
    """Replaying the caffeine run read "homozygous for the CYP1A2*1A allele" as
    nucleotide A; only a curator-declared alias may map a star allele."""
    resolved = caffeine_resolved()
    star = "Individuals homozygous for the CYP1A2*1A allele are rapid metabolizers"
    assert quote_names(star, "rs762551", "A", resolved) is None
    slow = "CYP1A2*1C carriers metabolize caffeine slowly"
    assert quote_names(slow, "rs762551", "C", resolved) is None
    assert quote_names(star, "rs762551", "A", resolved, {"*1A": "A"}) == "A"
    assert quote_names("the CYP1A2 -163A allele", "rs762551", "A", resolved) == "A"
    assert quote_names("the CYP1A2 A allele", "rs762551", "A", resolved) == "A"


def test_a_curator_declared_allele_name_is_read_and_overrides_the_model() -> None:
    quote = (
        'Individuals who are homozygous for the CYP1A2*1A allele are "rapid" '
        "caffeine metabolizers"
    )
    seed = caffeine_seed(
        phenotype_terms=["rapid caffeine metabolizer"],
        allele_aliases={"rs762551": {"*1A": "A", "*1F": "C"}},
    )
    finding, acquired = read(
        {
            "statement": "*1A homozygotes are rapid.",
            "quote": quote,
            "support": "supports",
            "rsid": "rs762551",
            "allele": "C",
            "phenotype": "rapid caffeine metabolizers",
        },
        SACHSE,
        seed,
    )
    assert finding is not None and (finding.support, finding.allele) == (
        "supports",
        "A",
    )
    assert any("curator-declared allele name" in w for w in acquired.warnings)
    assert plan_entry(
        seed, caffeine_resolved(), {"rs762551": ["C", "A"]}, [finding]
    ).strategy == ("decision_table")


def test_why_educational_names_the_closest_finding_and_the_rule() -> None:
    seed, resolved = caffeine_seed(), caffeine_resolved()
    alleles: dict[str, list[Allele]] = {"rs762551": ["C", "A"]}
    near = Finding(
        id="f4",
        source_id="pmid_10233211",
        statement="The A allele went with high inducibility.",
        locator="Abstract",
        support="supports",
        rsid="rs762551",
        allele="A",
        phenotype="CYP1A2 high inducibility",
    )
    [note] = why_educational(seed, resolved, alleles, [near])
    assert note.startswith("educational: rs762551: f4 names allele A")
    assert "phenotype_terms" in note
    declared = caffeine_seed(phenotype_terms=["high inducibility"])
    assert why_educational(declared, resolved, alleles, [near]) == []
    [none] = why_educational(seed, resolved, alleles, [])
    assert none == "educational: rs762551: no included paper reports it"


def test_a_direction_the_quote_gives_but_the_phenotype_hides_sets_nothing() -> None:
    """Review finding: the model wrote phenotype "caffeine metabolism" for a quote
    about slow metabolism, and the plan counted C as more processing speed."""
    paper = document(
        "7",
        "CYP1A2 rs762551 and caffeine",
        "Carriers of the CYP1A2 rs762551 C allele showed slow caffeine metabolism "
        "in every adult studied.",
    )
    item = {
        "statement": "C carriers metabolize caffeine slowly.",
        "quote": "Carriers of the CYP1A2 rs762551 C allele showed slow caffeine "
        "metabolism in every adult studied",
        "support": "supports",
        "rsid": "rs762551",
        "allele": "C",
        "phenotype": "caffeine metabolism",
    }
    finding, acquired = read(item, paper)
    assert finding is not None and (finding.support, finding.allele) == (
        "supports",
        None,
    )
    assert any("gives the trait a direction (slow)" in w for w in acquired.warnings)
    declared = caffeine_seed(phenotype_terms=["slow caffeine metabolism"])
    kept, _ = read(item, paper, declared)
    assert kept is not None and kept.allele == "C", "declared by the curator"
    assert not names_trait(
        "accelerated caffeine metabolism",
        "Caffeine Processing Speed",
        ["caffeine metabolism"],
    )


def test_the_reference_group_of_a_comparison_names_no_allele() -> None:
    """Review finding: "Compared with the AA genotype, C allele carriers ..."
    gave allele A, the comparison group."""
    resolved = caffeine_resolved()
    quote = (
        "Compared with the AA genotype, CYP1A2 rs762551 C allele carriers had "
        "lower caffeine metabolism"
    )
    assert quote_names(quote, "rs762551", "A", resolved) is None
    assert quote_names(quote, "rs762551", "C", resolved) == "C"
    paper = document("8", "CYP1A2 rs762551", quote + " in this cohort.")
    finding, _ = read(
        {
            "statement": "C carriers had lower metabolism.",
            "quote": quote,
            "support": "supports",
            "rsid": "rs762551",
            "phenotype": "caffeine metabolism",
        },
        paper,
    )
    assert finding is not None and finding.allele is None
