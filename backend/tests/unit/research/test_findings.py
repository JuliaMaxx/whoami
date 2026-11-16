"""Sources and findings from an acquisition, and model findings against a
scripted transport: verbatim quotes kept, fabricated ones dropped, foreign
rsIDs nulled, ids continuing the sequence."""

from pathlib import Path
from typing import Any

from backend.models.trait import Evidence
from backend.services.research.findings import (
    citation_name,
    llm_findings,
    model_finding,
    paper_source,
    quote_names,
    structured_findings,
)
from backend.services.research.types import Acquisition, Document, GwasAssociation

from . import fakes

PROMPTS = Path(__file__).resolve().parents[4] / "curation" / "prompts"


def paper(pmid: str, origin: str, authors: str, year: str, **extra: Any) -> Document:
    fields: dict[str, Any] = {
        "id": f"pmid-{pmid}",
        "pmid": pmid,
        "title": f"Paper {pmid}",
        "authors": authors,
        "year": year or None,
        "journal": "Journal of Examples",
        "abstract": f"Abstract of paper {pmid}.",
        "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        "origin": origin,
    }
    return Document(**{**fields, **extra})


def association(
    association_id: str,
    rsid: str | None,
    allele: str | None,
    trait: str,
    **extra: Any,
) -> GwasAssociation:
    fields: dict[str, Any] = {
        "association_id": association_id,
        "rsid": rsid,
        "effect_allele": allele,
        "reported_trait": trait,
        "efo_id": "OBA_1000840",
        "efo_trait": "alcohol consumption characteristic",
        "p_value": "2e-2658",
        "beta": "0.59 unit decrease",
        "study_accession": "GCST90662890",
        "pmid": "40436827",
        "sample": "153,950 Korean ancestry individuals",
        "mapped_genes": ["ALDH2"],
        "response_id": "006",
    }
    return GwasAssociation(**{**fields, **extra})


def acquisition() -> Acquisition:
    crabb = paper(
        "2562960",
        "seed",
        "Crabb DW, Edenberg HJ, Bosron WF, Li TK.",
        "1989",
        title="Genotypes for aldehyde dehydrogenase deficiency.",
        journal="The Journal of clinical investigation",
        doi="10.1172/jci113875",
        abstract="We found that the inactive ALDH2 allele is dominant in liver "
        "samples from Japanese subjects. Carriers of the rs671 A allele had low "
        "enzyme activity and alcohol flushing in every liver sample tested.",
        full_text="Methods. Liver samples were genotyped by allele-specific "
        "oligonucleotide hybridization in the laboratory of the authors.",
    )
    jee = paper(
        "40436827",
        "gwas",
        "Jee YH, Wang Y, Kraft P.",
        "2025",
        abstract="A genome-wide study of the ALDH2 rs671 genotype and drinking.",
    )
    lee = paper(
        "31302995",
        "search",
        "Lee S, Kim JS.",
        "2019",
        abstract="An ALDH2 polymorphism and facial flushing in Korean adults.",
    )
    return Acquisition(
        documents=[crabb, jee, lee],
        associations=[
            association("191847166", "rs671", "A", "Alcohol flushing"),
            association("191847156", "rs1229984", "C", "Alcohol flushing"),
            association(
                "192901121",
                "rs671",
                None,
                "Colorectal cancer (alcohol interaction)",
                study_accession="GCST90131430",
                pmid="35438744",
                sample="4,141 European ancestry cases",
                beta=None,
                odds_ratio="0.89",
            ),
            association("8", None, None, "Alcohol flushing"),
        ],
    )


def test_sources_cover_markers_papers_and_unfetched_studies() -> None:
    sources, findings = structured_findings(
        fakes.seed(), acquisition(), fakes.resolved()
    )
    assert [s.id for s in sources] == [
        "dbsnp_rs671",
        "pmid_2562960",
        "pmid_40436827",
        "pmid_31302995",
        "gwas_GCST90131430",
    ]
    dbsnp, crabb, jee, lee, study = sources
    assert dbsnp.url == "https://www.ncbi.nlm.nih.gov/snp/rs671"
    assert dbsnp.reference == "NCBI dbSNP, RefSNP rs671"
    assert crabb.name == "Crabb et al. 1989"
    assert crabb.url == "https://pubmed.ncbi.nlm.nih.gov/2562960/"
    assert crabb.reference == "The Journal of clinical investigation 1989"
    assert crabb.notes == "Genotypes for aldehyde dehydrogenase deficiency."
    assert crabb.doi == "10.1172/jci113875" and crabb.pmid == "2562960"
    assert jee.name == "Jee et al. 2025" and lee.name == "Lee and Kim 2019"
    assert study.url == "https://www.ebi.ac.uk/gwas/studies/GCST90131430"
    assert study.pmid == "35438744" and "4,141 European" in study.notes
    bare = paper_source(paper("1", "seed", "A B.", "", journal=None))
    assert bare.reference == "Europe PMC record" and bare.name == "A"
    Evidence(sources=sources, findings=findings)  # every finding resolves


def test_findings_are_numbered_and_classified() -> None:
    _, findings = structured_findings(fakes.seed(), acquisition(), fakes.resolved())
    assert [f.id for f in findings] == ["f1", "f2", "f3", "f4", "f5"]
    marker, lead, other, ratio, title = findings
    assert marker.source_id == "dbsnp_rs671" and marker.support == "context"
    assert marker.statement == "rs671 is a G to A change in ALDH2."
    assert marker.locator == "RefSNP record" and marker.rsid == "rs671"
    assert lead.support == "supports" and lead.rsid == "rs671"
    assert lead.allele == "A" and lead.source_id == "pmid_40436827"
    assert lead.locator == "GWAS Catalog association 191847166, study GCST90662890"
    assert lead.phenotype == "Alcohol flushing"
    assert lead.population == "153,950 Korean ancestry individuals"
    assert lead.statement == (
        "In the GWAS Catalog, the A allele of rs671 is associated with Alcohol "
        "flushing (p = 2e-2658; effect 0.59 unit decrease; sample: 153,950 Korean "
        "ancestry individuals)."
    )
    assert other.support == "context", "rs1229984 is not a resolved marker"
    assert (other.rsid, other.allele) == ("rs1229984", "C")
    assert ratio.support == "context" and ratio.allele is None
    assert ratio.source_id == "gwas_GCST90131430"
    assert "rs671 (effect allele not reported)" in ratio.statement
    assert "odds ratio 0.89" in ratio.statement and "; effect" not in ratio.statement
    assert title.source_id == "pmid_2562960" and title.locator == "Title"
    assert title.statement == "Genotypes for aldehyde dehydrogenase deficiency."
    assert all(f.quote is None for f in findings)


def test_citation_names() -> None:
    def name(authors: str, year: str = "2018") -> str:
        return citation_name(paper("1", "seed", authors, year))

    assert name("Järvelä IE.", "2005") == "Järvelä 2005"
    assert name("Davies NM, Holmes MV, Davey Smith G.") == "Davies et al. 2018"
    assert name("Smith J, Davey Smith G.") == "Smith and Davey Smith 2018"
    assert name("China Kadoorie Biobank Collaborative Group.", "2023") == (
        "China Kadoorie Biobank Collaborative Group 2023"
    )
    assert name("", "") == "Anonymous"


def test_model_findings_keep_verbatim_quotes_only() -> None:
    acquired = acquisition()
    sources, findings = structured_findings(fakes.seed(), acquired, fakes.resolved())
    transport = fakes.FakeTransport(
        [
            (
                200,
                {
                    "findings": [
                        {
                            "statement": "Carriers of the A allele had low activity.",
                            "quote": "Carriers of the  rs671 A allele had low enzyme "
                            "activity and alcohol flushing",
                            "support": "supports",
                            "rsid": "RS671",
                            "allele": "a",
                            "phenotype": "alcohol flushing",
                            "population": "Japanese subjects",
                            "locator": "Table 2",
                        },
                        {
                            "statement": "Acetaldehyde accumulates after drinking.",
                            "quote": "acetaldehyde accumulates after drinking in "
                            "every carrier tested here",
                            "support": "supports",
                            "rsid": "rs671",
                            "allele": "A",
                        },
                        {
                            "statement": "Liver samples came from Japanese subjects.",
                            "quote": "the inactive ALDH2 allele is dominant in liver "
                            "samples from Japanese subjects",
                            "support": "maybe",
                            "rsid": "rs1229984",
                            "allele": "G",
                            "locator": "Methods",
                        },
                        {
                            "statement": "The inactive allele is dominant.",
                            "quote": "the inactive ALDH2 allele is dominant in liver "
                            "samples",
                            "support": "supports",
                            "rsid": "rs671",
                            "allele": "A",
                        },
                        {
                            "statement": "Samples were genotyped by hybridization.",
                            "quote": "Liver samples were genotyped by allele-specific "
                            "oligonucleotide hybridization",
                            "support": "context",
                            "locator": "Abstract",
                        },
                        {
                            "statement": "ALDH2 matters.",
                            "quote": "the inactive ALDH2 allele",
                            "support": "supports",
                            "rsid": "rs671",
                            "allele": "A",
                        },
                        "not an object",
                    ]
                },
            ),
            (200, "no json here"),
            (200, {"findings": []}),
        ]
    )
    extra = llm_findings(
        fakes.seed(),
        acquired,
        fakes.resolved(),
        sources,
        findings,
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
    )
    assert [f.id for f in extra] == ["f6", "f7", "f8", "f9"]
    kept, foreign, unnamed, methods = extra
    assert kept.source_id == "pmid_2562960" and kept.support == "supports"
    assert (kept.rsid, kept.allele) == ("rs671", "A")
    assert kept.quote == (
        "Carriers of the rs671 A allele had low enzyme activity and alcohol flushing"
    )
    assert kept.population == "Japanese subjects"
    assert kept.locator == "Abstract", "where the quote is, not the model's claim"
    assert (foreign.rsid, foreign.allele) == (None, None), "foreign marker, no allele"
    assert foreign.support == "context" and foreign.locator == "Abstract"
    assert unnamed.support == "context", "the quote names no allele letter"
    assert (unnamed.rsid, unnamed.allele) == ("rs671", None)
    assert methods.locator == "Full text" and methods.support == "context"
    assert sum("quote is not in the text" in w for w in acquired.warnings) == 1
    assert sum("shorter than 8 words" in w for w in acquired.warnings) == 1
    assert sum("became context" in w for w in acquired.warnings) == 1
    assert any("pmid-40436827" in w and "JSON" in w for w in acquired.warnings)
    assert len(transport.requests) == 3
    system, user = (m["content"] for m in transport.requests[0]["messages"])
    assert "Alcohol Flush Reaction" in user and "rs671" in user
    assert "We found that the inactive ALDH2 allele" in user
    assert "{{" not in user and "{{" not in system
    Evidence(sources=sources, findings=[*findings, *extra])


def test_model_outage_returns_what_was_found_so_far() -> None:
    acquired = acquisition()
    sources, findings = structured_findings(fakes.seed(), acquired, fakes.resolved())
    reply = {
        "findings": [
            {
                "statement": "The inactive allele is dominant.",
                "quote": "the inactive ALDH2 allele is dominant in liver samples",
                "support": "supports",
                "rsid": "rs671",
                "allele": "A",
            }
        ]
    }
    transport = fakes.FakeTransport([(200, reply), (503, "down")])
    extra = llm_findings(
        fakes.seed(),
        acquired,
        fakes.resolved(),
        sources,
        findings,
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
    )
    assert [f.id for f in extra] == ["f6"]
    assert len(transport.requests) == 2, "the third paper is not attempted"
    assert any("stopped at pmid-40436827" in w for w in acquired.warnings)


def test_papers_without_text_or_source_are_not_sent_to_the_model() -> None:
    silent = paper("1", "seed", "A B.", "2000", abstract="")
    text = "Abstract of paper 2 about flushing after alcohol in many adults."
    known = paper("2", "seed", "A B.", "2000", abstract=text)
    orphan = paper("3", "seed", "A B.", "2000")
    acquired = Acquisition(documents=[silent, known, orphan])
    reply = {"findings": [{"statement": "x", "quote": text}]}
    transport = fakes.FakeTransport([(200, reply)])
    extra = llm_findings(
        fakes.seed(),
        acquired,
        fakes.resolved(),
        [paper_source(known)],
        [],
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
    )
    assert len(transport.requests) == 1, "only the paper with text and a source"
    [finding] = extra
    assert finding.id == "f1" and finding.source_id == "pmid_2"
    assert finding.support == "context" and finding.locator == "Abstract"


def test_only_the_reported_trait_decides_support_for_gwas_rows() -> None:
    """Every row under the searched ontology term carries that term; a row whose
    own trait is something else is context."""
    seed = fakes.seed().model_copy(update={"gwas_terms": ["alcohol consumption"]})
    acquired = Acquisition(
        associations=[
            association(
                "1",
                "rs671",
                "A",
                "Alcohol consumption (drinks per week)",
                efo_trait="alcohol consumption",
            ),
            association("2", "rs671", "A", "Alcohol flushing response"),
        ]
    )
    _, findings = structured_findings(seed, acquired, fakes.resolved())
    by_locator = {f.locator.split(",")[0]: f.support for f in findings}
    assert by_locator["GWAS Catalog association 1"] == "context"
    assert by_locator["GWAS Catalog association 2"] == "supports"


def test_the_model_reads_seed_papers_then_at_most_five_more() -> None:
    papers = [
        paper(str(number), "search", "A B.", "2000", abstract=f"On rs671 ({number}).")
        for number in range(10, 18)
    ]
    papers.insert(3, paper("2", "seed", "A B.", "2000"))
    acquired = Acquisition(documents=papers)
    transport = fakes.FakeTransport([(200, {"findings": []})] * 6)
    llm_findings(
        fakes.seed(),
        acquired,
        fakes.resolved(),
        [paper_source(document) for document in papers],
        [],
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
    )
    asked = [request["messages"][1]["content"] for request in transport.requests]
    assert len(asked) == 6
    assert "Abstract of paper 2." in asked[0], "the seed paper comes first"
    assert any("first 5 of 8 relevant other papers" in w for w in acquired.warnings)


def test_the_run_deadline_stops_model_findings() -> None:
    acquired = acquisition()
    sources, findings = structured_findings(fakes.seed(), acquired, fakes.resolved())
    transport = fakes.FakeTransport([])
    extra = llm_findings(
        fakes.seed(),
        acquired,
        fakes.resolved(),
        sources,
        findings,
        llm=fakes.client(transport),
        prompts_dir=PROMPTS,
        deadline=0.0,
    )
    assert extra == [] and transport.requests == []
    assert any("run deadline passed" in w for w in acquired.warnings)


def test_the_quote_must_tie_the_allele_to_an_effect() -> None:
    """Review probe: "rs671 G>A" names A as the change, not G; a bare genotype
    or an allele pair names no effect allele; a complement is reported as such."""
    resolved = fakes.resolved()

    def named(quote: str, allele: str) -> str | None:
        return quote_names(quote, "rs671", allele, resolved)

    substitution = "carriers of the rs671 G>A variant drank less alcohol per week"
    assert named(substitution, "G") is None
    assert named(substitution, "A") == "A"
    assert named(substitution, "C") is None, "C is the complement of G, the old side"
    assert named(substitution, "T") == "A", "the complement of the changed side"
    assert named("rs671 G to A change in ALDH2 carriers", "A") == "A"
    assert named("the rs671 AG genotype was common in the cohort", "A") is None
    assert named("the rs671 AG genotype was common in the cohort", "G") is None
    assert named("rs671 G/A was typed in every sample", "A") is None
    assert named("the rs671 A allele was linked to flushing", "A") == "A"
    assert named("allele A of rs671 was linked to flushing", "A") == "A"
    assert named("ALDH2 A carriers flushed after alcohol", "A") == "A"
    assert named("flushing was common in carriers of A at rs671", "A") == "A"
    assert named("ALDH2 -1510A was linked to flushing", "A") == "A"
    assert named("ALDH2 1510G>A was linked to flushing", "G") is None
    assert named("ALDH2 1510G/A was linked to flushing", "G") is None
    assert named("the A allele was linked to flushing", "A") is None, "no marker"


def model_item(quote: str, **extra: Any) -> dict[str, Any]:
    return {
        "statement": "The allele went with flushing.",
        "quote": quote,
        "support": "supports",
        "rsid": "rs671",
        **extra,
    }


def test_a_supporting_quote_must_state_its_phenotype() -> None:
    text = (
        "In this cohort the rs671 A allele was linked to higher alcohol consumption "
        "in men. The rs671 A allele was linked to alcohol flushing in every adult. "
        "The rs671 T allele was linked to alcohol flushing reported by every adult."
    )
    document = paper("9", "search", "A B.", "2000", abstract=text)
    acquired = Acquisition()

    def read(item: dict[str, Any]) -> Any:
        return model_finding(
            item,
            "f9",
            "pmid_9",
            document,
            text,
            fakes.resolved(),
            acquired,
            seed=fakes.seed(),
        )

    consumption = "the rs671 A allele was linked to higher alcohol consumption in men"
    # the phenotype the model claims is not what the quote says
    claimed = read(model_item(consumption, allele="A", phenotype="alcohol flushing"))
    assert (claimed.support, claimed.allele) == ("context", None)
    assert claimed.phenotype == "alcohol flushing"
    # the quote states it, but it is not the trait: context, never counted as
    # a study of the trait by the evidence note
    other = read(model_item(consumption, allele="A", phenotype="alcohol consumption"))
    assert (other.support, other.allele) == ("context", None)
    assert any("is not the trait" in w for w in acquired.warnings)
    flushing = "The rs671 A allele was linked to alcohol flushing in every adult."
    kept = read(model_item(flushing, allele="A", phenotype="alcohol flush reaction"))
    assert (kept.support, kept.allele) == ("supports", "A"), "the synonym is quoted"
    missing = read(model_item(flushing, allele="A"))
    assert missing.support == "context", "no phenotype given"
    assert sum("does not state its phenotype" in w for w in acquired.warnings) == 2
    reverse = (
        "The rs671 T allele was linked to alcohol flushing reported by every adult"
    )
    flipped = read(model_item(reverse, allele="A", phenotype="alcohol flushing"))
    assert (flipped.support, flipped.allele) == ("supports", "A")
    assert any("names T, the complement of allele A" in w for w in acquired.warnings)
