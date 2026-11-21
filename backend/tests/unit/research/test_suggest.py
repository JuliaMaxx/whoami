"""Seed suggestions from paper sentences: what is proposed, with which
evidence, and what is left out."""

from backend.services.research.suggest import direction_phrases, suggest_seed
from backend.services.research.types import Acquisition, Document

from .test_sentences import CORNELIS, resolved, seed

PHARMVAR = (
    "We highlight that the common -163C>A (rs762551) variant, which previously "
    "defined CYP1A2*1F, is now the sole core variant for a newly established "
    "group of CYP1A2*30 alleles."
)
NOMENCLATURE = (
    "The -163C>A variant of CYP1A2 has been found on haplotypes such as "
    "CYP1A2*13, *21 and *24."
)


def document(pmid: str, abstract: str, title: str = "A paper") -> Document:
    return Document(
        id=f"pmid-{pmid}",
        pmid=pmid,
        title=title,
        abstract=abstract,
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        origin="search",
    )


def suggestions(*documents: Document, labels: list[str] | None = None) -> dict:
    found = suggest_seed(
        seed(phenotype_terms=[], allele_aliases={}),
        Acquisition(documents=list(documents), gwas_labels=labels or []),
        resolved(),
    )
    return {(s.kind, s.value): s for s in found}


def test_phrases_of_direction_are_read_from_the_trait_words() -> None:
    assert direction_phrases(CORNELIS, seed()) == [
        "rapid caffeine metabolizer",
        "slow caffeine metabolizer",
    ]


def test_cornelis_and_pharmvar_give_phrases_and_allele_names() -> None:
    found = suggestions(document("1", CORNELIS), document("2", PHARMVAR))
    rapid = found[("phenotype_term", "rapid caffeine metabolizer")]
    assert rapid.evidence[0].sentence == CORNELIS
    assert rapid.note == "the same sentence also says: slow caffeine metabolizer"
    star = found[("allele_alias", "*1F")]
    assert (star.rsid, star.letter, star.papers) == ("rs762551", "A", 2)
    assert {e.sentence for e in star.evidence} == {CORNELIS, PHARMVAR}
    one_a = found[("allele_alias", "*1A")]
    assert one_a.letter is None and "no paper states" in (one_a.note or "")
    # the *30 of PharmVar is not used about the trait
    assert ("allele_alias", "*30") not in found


def test_a_list_of_star_alleles_is_not_suggested() -> None:
    assert not [
        key
        for key in suggestions(document("3", NOMENCLATURE))
        if key[0] == "allele_alias"
    ]


def test_markers_papers_and_gwas_labels() -> None:
    found = suggestions(
        document(
            "4",
            "The rs2472297 variant was linked to caffeine metabolism in adults.",
            title="CYP1A2 variants and caffeine metabolism",
        ),
        document("5", "Caffeine metabolism in broiler chickens.", title="Broilers"),
        labels=["caffeine measurement"],
    )
    assert found[("marker", "rs2472297")].papers == 1
    assert ("paper", "4") in found and ("paper", "5") not in found
    assert ("gwas_term", "caffeine measurement") in found


def test_gwas_lead_markers_are_offered_never_added() -> None:
    from backend.services.research.types import GwasAssociation

    rows = [
        GwasAssociation(
            association_id="1",
            rsid="rs2472297",
            effect_allele="T",
            reported_trait="Coffee consumption",
            p_value="2e-30",
            study_accession="GCST1",
            pmid="111",
            response_id="006",
        ),
        GwasAssociation(
            association_id="2",
            rsid="rs762551",  # already a seed marker
            effect_allele="A",
            reported_trait="Caffeine",
            response_id="006",
        ),
    ]
    found = suggest_seed(
        seed(phenotype_terms=[], allele_aliases={}),
        Acquisition(associations=rows),
        resolved(),
    )
    markers = [s for s in found if s.kind == "marker"]
    assert [s.value for s in markers] == ["rs2472297"]
    [evidence] = markers[0].evidence
    assert evidence.sentence == (
        "GWAS Catalog: the T allele of rs2472297 is associated with Coffee "
        "consumption (p = 2e-30)."
    )
    assert evidence.source_id == "gwas_GCST1" and evidence.pmid is None
    assert evidence.title == "GWAS Catalog study GCST1"


def test_supporting_findings_become_effect_suggestions_until_one_is_declared() -> None:
    from backend.models.trait import Finding
    from backend.services.research.types import Effect

    def finding(fid: str, allele: str, source: str, quote: str) -> Finding:
        return Finding(
            id=fid,
            source_id=source,
            statement=quote,
            locator="Abstract (sentence scan)",
            support="supports",
            rsid="rs762551",
            allele=allele,  # type: ignore[arg-type]
            quote=quote,
        )

    rapid = finding("f3", "A", "pmid_16522833", CORNELIS)
    reverse = finding("f4", "T", "pmid_2", "The T allele went with rapid metabolism.")
    other = finding("f5", "C", "pmid_3", "The C allele went with slow metabolism.")
    context = rapid.model_copy(update={"id": "f6", "support": "context"})
    bare = seed(phenotype_terms=[], allele_aliases={})
    acquisition = Acquisition(documents=[document("16522833", CORNELIS)])
    found = suggest_seed(
        bare, acquisition, resolved(), [rapid, reverse, other, context]
    )
    effects = {s.value: s for s in found if s.kind == "effect"}
    assert list(effects) == ["rs762551 A", "rs762551 C"], "A has two papers"
    a = effects["rs762551 A"]
    assert (a.rsid, a.letter, a.pmid, a.papers) == ("rs762551", "A", "16522833", 2)
    assert a.note and "reverse strand" in a.note and "other findings name C" in a.note
    assert [e.sentence for e in a.evidence][0] == CORNELIS
    assert effects["rs762551 C"].pmid == "3"
    declared = bare.model_copy(
        update={
            "effect": Effect(
                rsid="rs762551",
                allele="A",
                means="break down caffeine quickly",
                inheritance="recessive",
                pmid="16522833",
            )
        }
    )
    assert not [
        s
        for s in suggest_seed(declared, acquisition, resolved(), [rapid])
        if s.kind == "effect"
    ]


def test_an_effect_at_a_c_g_site_says_to_check_the_strand() -> None:
    from backend.models.trait import Finding

    marker = resolved()["rs762551"].model_copy(
        update={"reference_allele": "C", "alleles": ["C", "G"]}
    )
    finding = Finding(
        id="f3",
        source_id="pmid_1",
        statement="The C allele went with rapid caffeine metabolism.",
        locator="Abstract",
        support="supports",
        rsid="rs762551",
        allele="C",
    )
    [effect] = [
        s
        for s in suggest_seed(
            seed(phenotype_terms=[], allele_aliases={}),
            Acquisition(),
            {"rs762551": marker},
            [finding],
        )
        if s.kind == "effect"
    ]
    assert effect.note and "check the strand" in effect.note
