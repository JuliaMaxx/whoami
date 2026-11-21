"""Stage 2 without a model: the run picks the effect's paper when the curator
gives no PMID, chooses snippets for the prompt, and the checks stay quiet
about background findings."""

from backend.models.trait import Allele, Finding
from backend.services.research import templates
from backend.services.research.checks import PICKED_NOTE, check_entry
from backend.services.research.findings import paper_source, pick_paper
from backend.services.research.sentences import METHOD, snippet_score, snippets
from backend.services.research.types import Document

from . import fakes

ALLELES: dict[str, list[Allele]] = {"rs671": ["G", "A"]}


def paper(
    pmid: str, title: str, origin: str = "search", cited: int = 0, abstract: str = ""
) -> Document:
    return Document(
        id=f"pmid-{pmid}",
        pmid=pmid,
        title=title,
        authors="Smith A, Jones B, Lee C.",
        year="2020",
        abstract=abstract,
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        origin=origin,  # type: ignore[arg-type]
        cited=cited,
    )


def test_the_paper_pick_order() -> None:
    """The curator's papers first, then the others most cited first; the title
    must name the marker or its gene and a trait word."""
    seed = fakes.seed().model_copy(update={"pmids": []})
    resolved = fakes.resolved()
    documents = [
        paper("1", "Alcohol flushing in East Asia"),  # no marker
        paper("2", "ALDH2 and esophageal cancer", cited=500),  # no trait word
        paper("3", "The ALDH2 flushing variant", cited=10),
        paper("4", "rs671, alcohol and blood pressure", cited=90),
        paper("5", "Seed paper on rs671 and alcohol", origin="seed"),
    ]
    assert pick_paper(seed, documents, resolved) == documents[4], "seed first"
    without_seed = documents[:4]
    assert pick_paper(seed, without_seed, resolved) == documents[3], "most cited"
    assert pick_paper(seed, documents[:2], resolved) is None
    # No title names the marker: a title with a trait word whose abstract
    # names it (lactase papers rarely put rs4988235 in the title).
    abstract_only = paper(
        "6", "Alcohol and the face", abstract="Carriers of rs671 were studied."
    )
    assert pick_paper(seed, [*documents[:2], abstract_only], resolved) == abstract_only
    assert pick_paper(seed, [*documents, abstract_only], resolved) == documents[4]
    assert pick_paper(seed, documents, {}) is None, "an unresolved marker: no pick"


def test_the_deciding_markers_row_counts_with_a_gwas_term_from_either_search() -> None:
    """A row found by the curator's GWAS term and by the search by rsID is
    judged the same way: the term never weakens it."""
    from backend.services.research.findings import structured_findings
    from backend.services.research.types import Acquisition, GwasAssociation

    row = GwasAssociation(
        association_id="9",
        rsid="rs671",
        effect_allele="A",
        reported_trait="Facial flushing",
        p_value="1e-20",
        response_id="001",
    )
    seed = fakes.seed().model_copy(update={"gwas_terms": ["facial flushing"]})
    for found in (
        Acquisition(marker_associations=[row]),
        Acquisition(associations=[row], marker_associations=[row]),
    ):
        _, findings = structured_findings(seed, found, fakes.resolved())
        [hit] = [f for f in findings if f.locator.startswith("GWAS Catalog")]
        assert hit.support == "supports"
    # A one-word label inside the trait name is not the trait.
    short = row.model_copy(update={"reported_trait": "Alcohol"})
    _, findings = structured_findings(
        fakes.seed(), Acquisition(associations=[short]), fakes.resolved()
    )
    [hit] = [f for f in findings if f.locator.startswith("GWAS Catalog")]
    assert hit.support == "context"


def test_a_picked_paper_is_cited_and_flagged_for_the_curator() -> None:
    effect = fakes.effect().model_copy(update={"pmid": None})
    sources = fakes.sources()
    finding = templates.declared_finding(
        effect, "f9", sources, ALLELES["rs671"], picked="2562960"
    )
    assert finding is not None and finding.source_id == "pmid_2562960"
    assert "picked by the run" in finding.statement
    sources = [
        templates.picked_source(s) if s.id == finding.source_id else s for s in sources
    ]
    assert sources[1].notes.endswith(PICKED_NOTE)
    scanned = Finding(
        id="f8",
        source_id="pmid_2562960",
        statement="Carriers of the rs671 A allele flush.",
        quote="Carriers of the rs671 A allele flush.",
        locator="Abstract (sentence scan)",
        support="supports",
        rsid="rs671",
        allele="A",
    )
    entry = templates.draft_entry(
        fakes.seed().model_copy(update={"effect": effect}),
        fakes.resolved(),
        ALLELES,
        sources,
        [*fakes.findings(), scanned, finding],
        provenance=fakes.provenance(),
    )
    results = check_entry(entry, fakes.resolved(), effect=effect)
    [picked] = [r for r in results if r.name == "effect_paper_picked"]
    assert picked.level == "warning"
    assert "'Dominant inactive ALDH2 allele.'" in picked.message, "its title"
    assert PICKED_NOTE not in picked.message
    assert 'It says: "Carriers of the rs671 A allele flush."' in picked.message
    assert not [r for r in results if r.name == "effect_source_missing"]

    # No paper found: an error that blocks approval.
    bare = templates.draft_entry(
        fakes.seed().model_copy(update={"effect": effect}),
        fakes.resolved(),
        ALLELES,
        fakes.sources(),
        fakes.findings(),
        provenance=fakes.provenance(),
    )
    [missing] = [
        r
        for r in check_entry(bare, fakes.resolved(), effect=effect)
        if r.name == "effect_source_missing"
    ]
    assert missing.level == "error"
    assert missing.message == "no paper found for the effect; enter a PMID"


def test_snippets_rank_the_informative_sentences_first() -> None:
    """Design sentences are skipped; a sentence about how the trait works
    comes before one that only names the marker, and the title counts as a
    sentence of its paper."""
    seed = fakes.seed()
    effect_paper = paper(
        "1",
        "ALDH2 and alcohol flushing",
        abstract=(
            "We present a stratified analysis of rs671 and alcohol flushing. "
            "We identified variants in ALDH2 linked to alcohol flushing. "
            "Subjects were genotyped for rs671 before alcohol was given. "
            "Carriers of the rs671 A allele showed facial flushing after alcohol. "
            "The ALDH2 enzyme breaks down acetaldehyde, so alcohol flushing follows."
        ),
    )
    other = paper(
        "2",
        "Another study",
        abstract="In this cohort rs671 was tied to alcohol flushing in women.",
    )
    unrelated = paper("3", "Gout", abstract="rs671 and gout were studied.")
    chosen = snippets(
        seed, [other, unrelated, effect_paper], fakes.resolved(), "rs671", effect_paper
    )
    assert [(d.pmid, s.split()[0]) for d, s in chosen] == [
        ("1", "The"),  # enzyme, breaks down: how flushing comes about
        ("1", "Carriers"),  # names rs671
        ("2", "In"),
        ("1", "ALDH2"),  # the title
    ]
    assert not any(s.startswith(("We ", "Subjects")) for _, s in chosen)


def test_a_trait_sentence_outranks_statistical_method_talk() -> None:
    """The alcohol flush run of 2026-11-19 put two method sentences of Cho et
    al. at ranks 4 and 8; a sentence about the trait now comes first."""
    seed = fakes.seed()
    cho = paper(
        "1",
        "Cho et al.",
        abstract=(
            "However, we observed that the power to detect causal effects was "
            "attenuated in CKB when using self-reported alcohol flushing compared "
            "with the genetic IV of rs671. "
            "The estimates were more precise when using the rs671 genotype as an "
            "IV for alcohol flushing. "
            "Carriers of the rs671 A allele show alcohol flushing."
        ),
    )
    chosen = snippets(seed, [cho], fakes.resolved(), "rs671")
    assert chosen[0][1].startswith("Carriers"), [s for _, s in chosen]
    method = "The power to detect rs671 effects on alcohol flushing was reduced."
    plain = "The size of rs671 effects on alcohol flushing was reduced."
    assert snippet_score(method, seed, "rs671", cho, None) == (
        snippet_score(plain, seed, "rs671", cho, None) - 5
    )
    for talk in (
        "with 80% statistical power",
        "rs671 as an instrumental variable",
        "genetic IVs",
        "a Mendelian randomisation study",
    ):
        assert METHOD.search(talk), talk
    for other in (
        "hyperprolinemia type IV",
        "ethanol given as an IV infusion",
        "ethanol given as an IV  infusion",
        "ethanol given as an IV-infusion",
        "IVF",
        "peak muscle power output",
    ):
        assert not METHOD.search(other), other


def test_snippets_cap_each_paper_and_skip_other_traits() -> None:
    seed = fakes.seed()
    busy = paper(
        "1",
        "rs671 study",
        abstract=" ".join(
            f"The rs671 variant reduces ALDH2 activity in alcohol flushing case {n}."
            for n in range(5)
        ),
    )
    other_trait = paper(
        "2",
        "Hair",
        abstract="The rs671 variant was tied to hair flushing.",  # one trait word
    )
    chosen = snippets(seed, [busy, other_trait], fakes.resolved(), "rs671")
    assert [d.pmid for d, _ in chosen] == ["1", "1", "1"]


def test_background_findings_and_dbsnp_sources_raise_no_warnings() -> None:
    entry = templates.draft_entry(
        fakes.seed(),
        fakes.resolved(),
        ALLELES,
        [
            *fakes.sources(),
            paper_source(paper("7", "rs671 background")).model_copy(
                update={"pmid": None}
            ),
        ],
        [
            *fakes.findings(),
            Finding(
                id="f5",
                source_id="pmid_7",
                statement="Background.",
                locator="Abstract (snippet)",
                support="context",
            ),
        ],
        provenance=fakes.provenance(),
    )
    results = check_entry(entry, fakes.resolved())
    unused = [r.message for r in results if r.name == "unused_finding"]
    assert unused == [], "context findings are background"
    unidentified = [r.message for r in results if r.name == "source_unidentified"]
    assert unidentified == ["source pmid_7 has no PMID or DOI"], "dbSNP is skipped"
