"""The sentence scan: supporting findings from paper sentences by rules alone,
and the sentences it must not count."""

from backend.models.trait import Finding, Placement, Source
from backend.services.research.sentences import (
    MAX_PER_DOCUMENT,
    sentence_findings,
    split_sentences,
)
from backend.services.research.types import (
    Acquisition,
    Document,
    ResolvedMarker,
    Seed,
)

CORNELIS = (
    'Individuals who are homozygous for the CYP1A2*1A allele are "rapid" caffeine '
    'metabolizers, whereas carriers of the variant CYP1A2*1F are "slow" caffeine '
    "metabolizers."
)


def seed(**update: object) -> Seed:
    base = Seed(
        trait_id="caffeine_metabolism",
        name="Caffeine Processing Speed",
        category="nutrition",
        synonyms=["caffeine metabolism"],
        rsids=["rs762551"],
        phenotype_terms=["rapid caffeine metabolizer", "fast caffeine metabolism"],
        allele_aliases={"rs762551": {"*1A": "A"}},
    )
    return base.model_copy(update=update)


def resolved() -> dict[str, ResolvedMarker]:
    return {
        "rs762551": ResolvedMarker(
            rsid="rs762551",
            gene="CYP1A2",
            reference_allele="C",
            alleles=["C", "A"],
            placements=[
                Placement(genome_build="GRCh37", chromosome="15", position=75041917)
            ],
            url="https://api.ncbi.nlm.nih.gov/variation/v0/refsnp/762551",
        )
    }


def paper(abstract: str) -> tuple[Document, Source]:
    document = Document(
        id="pmid-1",
        pmid="1",
        title="A paper",
        abstract=abstract,
        url="https://pubmed.ncbi.nlm.nih.gov/1/",
        origin="search",
    )
    source = Source(
        id="pmid_1",
        name="A paper",
        url="https://pubmed.ncbi.nlm.nih.gov/1/",
        reference="A journal 2020",
        notes="A paper.",
    )
    return document, source


def scan(abstract: str, the_seed: Seed | None = None) -> list[Finding]:
    document, source = paper(abstract)
    found = sentence_findings(
        the_seed or seed(),
        Acquisition(documents=[document]),
        resolved(),
        [source],
        [],
    )
    return [f for f in found if f.support == "supports"]


def test_sentences_split_at_ends_but_not_inside() -> None:
    text = (
        "Smith et al. found it, e.g. in Asians. rs762551 was typed. *1A carriers "
        "were fast. The ratio was 0. 15 in smokers (Fig. 2). 163 subjects joined."
        "\n\nA new paragraph"
    )
    assert split_sentences(text) == [
        "Smith et al. found it, e.g. in Asians.",
        "rs762551 was typed.",
        "*1A carriers were fast.",
        "The ratio was 0. 15 in smokers (Fig. 2).",
        "163 subjects joined.",
        "A new paragraph",
    ]


def test_the_cornelis_sentence_supports_the_a_allele() -> None:
    [finding] = scan(f"Coffee is common. {CORNELIS} Cases were genotyped.")
    assert (finding.allele, finding.rsid) == ("A", "rs762551")
    assert finding.locator == "Abstract (sentence scan)"
    assert finding.quote == CORNELIS


def test_both_star_alleles_declared_the_clause_with_the_trait_decides() -> None:
    both = seed(allele_aliases={"rs762551": {"*1A": "A", "*1F": "C"}})
    [finding] = scan(CORNELIS, both)
    assert finding.allele == "A"


def test_a_negated_sentence_counts_for_nothing() -> None:
    assert not scan(
        "The rs762551 AA genotype was not associated with rapid caffeine "
        "metabolism in this cohort of adults."
    )
    assert not scan(
        "Fast caffeine metabolism did not differ between rs762551 A allele "
        "carriers and the other participants."
    )


def test_another_variant_of_the_same_gene_is_not_this_marker() -> None:
    assert not scan(
        "Carriers of the CYP1A2 -3860A allele showed fast caffeine metabolism "
        "in the included cohort of smokers."
    )


def test_an_allele_in_letter_notation_with_a_declared_phrase_supports() -> None:
    [finding] = scan(
        "Carriers of the rs762551 A allele had fast caffeine metabolism "
        "compared with the other participants."
    )
    assert finding.allele == "A"


def test_sentences_that_do_not_settle_one_allele_are_skipped() -> None:
    # heterozygous only, two letters, or an undeclared direction
    assert not scan(
        "Participants with the rs762551 AC genotype showed fast caffeine "
        "metabolism after a single dose."
    )
    assert not scan(
        "The rs762551 A allele and the C allele both went with fast caffeine "
        "metabolism in the trial."
    )
    assert not scan(
        "Carriers of the rs762551 C allele showed slow caffeine metabolism "
        "after a standard dose of coffee."
    )


def test_the_scan_replaces_a_model_context_finding_and_caps_per_paper() -> None:
    document, source = paper(CORNELIS)
    model = Finding(
        id="f7",
        source_id="pmid_1",
        statement="Rapid and slow metabolizers.",
        locator="Abstract",
        support="context",
        quote=CORNELIS,
    )
    [merged] = sentence_findings(
        seed(), Acquisition(documents=[document]), resolved(), [source], [model]
    )
    assert merged.id == "f7" and merged.support == "supports"
    many = " ".join(
        f"Carriers of the rs762551 A allele in group {name} had fast caffeine "
        "metabolism after coffee."
        for name in "BCDEFG"
    )
    assert len(scan(many)) == MAX_PER_DOCUMENT
