"""Acquisition against a fake fetch: saved responses, parsing, dedupe, failures.

The JSON fixtures are real Europe PMC and GWAS Catalog responses trimmed to the
fields the code reads (the literature search carries the first seed paper once
more, to exercise deduplication); the JATS sample is hand-written in the
Europe PMC full text format."""

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from backend.services.research import acquire as acquire_module
from backend.services.research.acquire import (
    EPMC_BASE,
    GWAS_BASE,
    MAX_FULL_TEXT,
    MAX_REQUESTS,
    acquire,
    association_from_row,
    document_from_row,
    epmc_search_url,
    full_text_from_jats,
    names_trait_word,
    p_value_number,
    plain_text,
    rsid_query,
    search_names,
    trait_words,
)
from backend.services.research.types import Seed

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "research"
NOT_FOUND = (404, b'{"error": "not found"}')


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def paper_url(pmid: str) -> str:
    return epmc_search_url(f"EXT_ID:{pmid} AND SRC:MED", 1)


def seed() -> Seed:
    return Seed(
        trait_id="alcohol_flush",
        name="Alcohol Flush Reaction",
        category="health",
        synonyms=["alcohol flushing", "alcohol flush", "Asian flush"],
        rsids=["rs671"],
        pmids=["2562960", "37875790"],
        gwas_terms=["alcohol flushing", "alcohol consumption"],
    )


def answers() -> dict[str, tuple[int, bytes]]:
    """What the fake network returns, keyed by the exact URL."""
    traits = f"{GWAS_BASE}/efo-traits?efo_trait="
    associations = f"{GWAS_BASE}/associations?efo_id="
    studies = f"{GWAS_BASE}/studies/"
    search = 'TITLE_ABS:"Alcohol Flush Reaction" AND SRC:MED'
    return {
        epmc_search_url('TITLE_ABS:"alcohol flush" AND SRC:MED', 6): (
            500,
            b'{"error": "server"}',
        ),
        paper_url("2562960"): (200, fixture("epmc-pmid-2562960.json")),
        paper_url("37875790"): (200, fixture("epmc-pmid-37875790.json")),
        f"{EPMC_BASE}/PMC10594868/fullTextXML": (200, fixture("jats-sample.xml")),
        f"{traits}alcohol+flushing&page=0&size=3": (
            200,
            fixture("gwas-traits-alcohol-flushing.json"),
        ),
        f"{traits}alcohol+consumption&page=0&size=3": (
            200,
            fixture("gwas-traits-alcohol-consumption.json"),
        ),
        f"{associations}OBA_1000840&show_child_trait=false&page=0&size=50": (
            200,
            fixture("gwas-assoc-OBA_1000840.json"),
        ),
        f"{associations}EFO_0007645&show_child_trait=false&page=0&size=50": (
            200,
            fixture("gwas-assoc-EFO_0007645.json"),
        ),
        f"{studies}GCST90662890": (200, fixture("gwas-study-GCST90662890.json")),
        f"{studies}GCST90399355": (200, fixture("gwas-study-GCST90399355.json")),
        f"{studies}GCST90131430": (200, fixture("gwas-study-GCST90131430.json")),
        paper_url("40436827"): (200, fixture("epmc-pmid-40436827.json")),
        paper_url("37641821"): (200, fixture("epmc-pmid-37641821.json")),
        paper_url("35438744"): (500, b'{"error": "server"}'),
        paper_url("33861876"): (200, b"<html>not json</html>"),
        epmc_search_url(search, 6): (
            200,
            fixture("epmc-search-alcohol-flush-reaction.json"),
        ),
    }


class FakeFetch:
    """Scripted answers by URL, anything else is a 404; records every URL."""

    def __init__(self, answers: dict[str, tuple[int, bytes]]) -> None:
        self.answers = answers
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        return self.answers.get(url, NOT_FOUND)


def test_every_response_is_saved_with_its_hash_and_record(tmp_path: Path) -> None:
    fetch = FakeFetch(answers())
    result = acquire(seed(), destination=tmp_path, fetch=fetch, limit=6)
    assert len(result.responses) == len(fetch.urls) == 17
    assert [r.id for r in result.responses] == [f"{n:03d}" for n in range(1, 18)]
    for record in result.responses:
        assert record.url == fetch.urls[int(record.id) - 1]
        assert record.path and record.sha256 and record.elapsed_seconds >= 0
        saved = (tmp_path / record.path).read_bytes()
        assert saved == fetch.answers.get(record.url, NOT_FOUND)[1]
        assert hashlib.sha256(saved).hexdigest() == record.sha256
    first = result.responses[0]
    assert first.reason == "seed paper PMID 2562960"
    assert first.path == "responses/001.json"
    assert first.status == 200 and first.error is None
    assert result.responses[2].path == "responses/003.xml"
    failed = result.responses[6]
    assert failed.reason == "literature search 'alcohol flush'"
    assert failed.status == 500 and failed.error == "HTTP 500"
    warnings = result.warnings
    assert any("007" in w and "HTTP 500" in w for w in warnings)
    assert any("016" in w and "not a JSON object" in w for w in warnings)
    assert any("trait matches 'alcohol flushing'" in w for w in warnings)
    assert any("GCST012336" in w and "HTTP 404" in w for w in warnings)
    assert any("1 GWAS association row(s) dropped" in w for w in warnings)


def test_requests_follow_the_seed_gwas_search_order(tmp_path: Path) -> None:
    fetch = FakeFetch(answers())
    result = acquire(seed(), destination=tmp_path, fetch=fetch, limit=6)
    assert [r.reason for r in result.responses] == [
        "seed paper PMID 2562960",
        "seed paper PMID 37875790",
        "full text PMC10594868 (PMID 37875790)",
        "literature search 'rs671'",
        "literature search 'Alcohol Flush Reaction'",
        "literature search 'alcohol flushing'",
        "literature search 'alcohol flush'",
        "GWAS trait search 'alcohol flushing'",
        "GWAS trait search 'alcohol consumption'",
        "GWAS associations for OBA_1000840 (alcohol consumption characteristic)",
        "GWAS associations for EFO_0007645 "
        "(longitudinal alcohol consumption measurement)",
        "GWAS study GCST90662890",
        "GWAS study GCST012336",
        "GWAS study GCST90399355",
        "GWAS paper PMID 40436827",
        "GWAS paper PMID 33861876",
        "GWAS paper PMID 37641821",
    ]
    by_marker = next(
        r for r in result.responses if r.reason == "literature search 'rs671'"
    )
    assert by_marker.url == epmc_search_url(
        '"rs671" AND TITLE_ABS:(alcohol OR flush OR flushing OR asian) AND SRC:MED',
        6,
        "CITED desc",
    )
    assert "sort=CITED+desc" in by_marker.url


def test_the_marker_search_comes_before_the_gwas_papers_under_the_cap(
    tmp_path: Path,
) -> None:
    """38 seed papers leave room for two requests: the search by rsID comes
    first, the GWAS requests are cut."""
    many = seed().model_copy(update={"pmids": [str(1000 + n) for n in range(38)]})
    body = fixture("epmc-pmid-2562960.json")
    scripted = answers()

    def fetch(url: str) -> tuple[int, bytes]:
        if url in scripted:
            return scripted[url]
        return (200, body) if "EXT_ID" in url else NOT_FOUND

    result = acquire(many, destination=tmp_path, fetch=fetch, limit=6)
    reasons = [r.reason for r in result.responses]
    assert reasons[38:] == [
        "literature search 'rs671'",
        "literature search 'Alcohol Flush Reaction'",
    ]
    assert not any(reason.startswith("GWAS") for reason in reasons)


def test_rsid_query_uses_the_trait_words() -> None:
    """A seed with only a name still finds papers: the words of the name and
    synonyms, not the exact phrase, minus the stop list and gene symbols."""
    lactose = Seed(
        trait_id="lactose", name="Lactose Digestion Ability", category="nutrition"
    )
    assert trait_words(lactose) == ["lactose", "digestion"]
    assert rsid_query("rs4988235", trait_words(lactose)) == (
        '"rs4988235" AND TITLE_ABS:(lactose OR digestion) AND SRC:MED'
    )
    caffeine = Seed(
        trait_id="caffeine",
        name="Caffeine Processing Speed",
        category="nutrition",
        synonyms=["CYP1A2 caffeine metabolism", "bitter taste perception"],
        keywords=["CYP1A2"],
    )
    assert trait_words(caffeine) == [
        "caffeine",
        "metabolism",
        "bitter",
        "taste",
    ], "no gene symbol; the stop list drops processing, speed and perception"
    assert rsid_query("rs671", []) == '"rs671" AND SRC:MED'
    assert names_trait_word("A lactose-free diet", ["lactose"])
    assert not names_trait_word("Lactoserum proteins", ["lactose"])
    names = seed().model_copy(update={"synonyms": ["ALCOHOL FLUSH REACTION", "x"]})
    assert search_names(names) == ["Alcohol Flush Reaction", "x"]


def test_p_value_number_is_exact_and_falls_back_to_p_value() -> None:
    assert p_value_number({"pvalue_mantissa": 2, "pvalue_exponent": -2658}) == (
        Decimal("2e-2658")
    )
    assert p_value_number({"pvalue_mantissa": 5, "pvalue_exponent": -8}) == (
        Decimal("5e-8")
    )
    assert p_value_number({"p_value": 1e-06}) == Decimal("0.000001")
    assert p_value_number({"p_value": "n/a"}) is None
    assert p_value_number({}) is None
    assert p_value_number({"p_value": "NaN"}) is None, "would raise on compare"
    assert (
        p_value_number({"pvalue_mantissa": float("nan"), "pvalue_exponent": -9}) is None
    )
    assert p_value_number({"p_value": "-1e-9"}) is None


def test_only_significant_rows_are_kept_strongest_first(tmp_path: Path) -> None:
    def row(identifier: int, mantissa: float, exponent: int) -> dict[str, Any]:
        return {
            "association_id": identifier,
            "reported_trait": ["Alcohol flushing"],
            "snp_allele": [{"rs_id": f"rs{identifier}", "effect_allele": "A"}],
            "pvalue_mantissa": mantissa,
            "pvalue_exponent": exponent,
        }

    rows = [
        row(1, 1, -6),  # not genome-wide significant
        row(2, 5, -8),  # at the threshold: dropped
        row(3, 4.9, -8),
        row(4, 2, -300),
        row(5, 3, -12),
        {"association_id": 6, "snp_allele": [{"rs_id": "rs6"}]},  # no p-value
    ]
    traits = {"_embedded": {"efo_traits": [{"efo_id": "EFO_1", "efo_trait": "x y"}]}}
    body = {"_embedded": {"associations": rows}}
    fetch = FakeFetch(
        {
            f"{GWAS_BASE}/efo-traits?efo_trait=x&page=0&size=3": (
                200,
                json.dumps(traits).encode(),
            ),
            f"{GWAS_BASE}/associations?efo_id=EFO_1&show_child_trait=false"
            "&page=0&size=50": (200, json.dumps(body).encode()),
        }
    )
    bare = seed().model_copy(
        update={"pmids": [], "rsids": [], "gwas_terms": ["x"], "synonyms": []}
    )
    result = acquire(bare, destination=tmp_path, fetch=fetch, limit=2)
    assert [a.association_id for a in result.associations] == ["4", "5"]
    assert any("3 GWAS association row(s) dropped" in w for w in result.warnings)


def test_documents_keep_their_first_origin_and_response_ids(tmp_path: Path) -> None:
    fetch = FakeFetch(answers())
    result = acquire(seed(), destination=tmp_path, fetch=fetch, limit=6)
    assert [(d.pmid, d.origin) for d in result.documents] == [
        ("2562960", "seed"),
        ("37875790", "seed"),
        ("28765780", "search"),
        ("31302995", "search"),
        ("26693506", "search"),
        ("40436827", "gwas"),
        ("37641821", "gwas"),
    ]
    crabb, cho = result.documents[:2]
    assert crabb.response_ids == ["001", "005"], "found again by the search"
    assert crabb.id == "pmid-2562960" and crabb.pmcid == "PMC303676"
    assert crabb.doi == "10.1172/jci113875" and crabb.year == "1989"
    assert crabb.journal == "The Journal of clinical investigation"
    assert crabb.authors == "Crabb DW, Edenberg HJ, Bosron WF, Li TK."
    assert crabb.url == "https://pubmed.ncbi.nlm.nih.gov/2562960/"
    assert crabb.open_access is False and crabb.full_text is None
    assert crabb.abstract.startswith("Many Orientals lack the mitochondrial")
    assert cho.open_access is True and cho.response_ids == ["002", "003"]
    assert cho.abstract.startswith("Background Although it is known that")
    assert "<h4>" not in cho.abstract and "Methods We performed" in cho.abstract
    assert cho.full_text is not None
    assert cho.full_text.startswith("Background\n\nAlcohol flushing is a response")


def test_associations_are_parsed_with_their_study_samples(tmp_path: Path) -> None:
    fetch = FakeFetch(answers())
    result = acquire(seed(), destination=tmp_path, fetch=fetch, limit=6)
    rows = {a.association_id: a for a in result.associations}
    assert list(rows) == [  # strongest first; 192901121 (p = 1e-6) is dropped
        "191847166",
        "191847156",
        "80685641",
        "227812130",
        "191847161",
    ]
    lead = rows["191847166"]
    assert (lead.rsid, lead.effect_allele) == ("rs671", "A")
    assert lead.reported_trait == "Daily alcohol intake"
    assert lead.efo_id == "OBA_1000840"
    assert lead.efo_trait == "alcohol consumption characteristic"
    assert lead.p_value == "2e-2658" and lead.beta == "0.58966 unit decrease"
    assert lead.odds_ratio is None and lead.study_accession == "GCST90662890"
    assert lead.pmid == "40436827" and lead.mapped_genes == ["ALDH2"]
    assert lead.sample == "153,950 Korean ancestry individuals"
    assert lead.response_id == "010"
    duplicated = rows["191847161"]
    assert (duplicated.rsid, duplicated.effect_allele) == ("rs146798344", "A")
    assert duplicated.mapped_genes == ["CMKLR1"]
    unknown = rows["227812130"]
    assert (unknown.rsid, unknown.effect_allele) == ("rs1229984", None)
    assert unknown.sample == "129,324 Korean ancestry individuals"
    weak = json.loads(fixture("gwas-assoc-OBA_1000840.json"))["_embedded"][
        "associations"
    ][4]
    ratio = association_from_row(weak, "OBA_1000840", "006")
    assert ratio is not None
    assert ratio.odds_ratio == "0.89" and ratio.beta is None
    assert ratio.p_value == "1e-6"
    second = rows["80685641"]
    assert second.efo_id == "EFO_0007645" and second.response_id == "011"
    assert second.sample is None, "its study answered 404"


def test_rows_with_several_markers_or_no_identity() -> None:
    base: dict[str, Any] = {"association_id": 1, "reported_trait": ["x"]}
    haplotype = association_from_row(
        {
            **base,
            "snp_allele": [
                {"rs_id": "rs1", "effect_allele": "A"},
                {"rs_id": "rs2", "effect_allele": "C"},
            ],
        },
        "EFO_1",
        "001",
    )
    assert haplotype is not None
    assert (haplotype.rsid, haplotype.effect_allele) == (None, None)
    legacy = association_from_row(
        {**base, "snp_effect_allele": ["RS671-a"]}, "EFO_1", "001"
    )
    assert legacy is not None
    assert (legacy.rsid, legacy.effect_allele) == ("rs671", "A")
    assert legacy.reported_trait == "x" and legacy.efo_trait is None
    assert association_from_row({"snp_allele": []}, "EFO_1", "001") is None
    plain = association_from_row(
        {**base, "p_value": 0.05, "beta_num": 0.2, "beta_direction": "increase"},
        "EFO_1",
        "001",
    )
    assert plain is not None
    assert plain.p_value == "0.05" and plain.beta == "0.2 increase"


def test_full_text_keeps_body_paragraphs_and_titles_only() -> None:
    text = full_text_from_jats(fixture("jats-sample.xml"))
    parts = text.split("\n\n")
    assert parts[0] == "Background"
    assert parts[1].startswith("Alcohol flushing is a response to alcohol")
    assert "an intermediate product" in parts[1], "inline markup is stripped"
    assert "Study participants" in parts
    assert "Flushing was recorded by questionnaire." in parts, "list items"
    assert "Characteristics of the participants" in parts, "table captions"
    assert "Value" not in text, "table cells are left out"
    assert "Brooks PJ" not in text, "the reference list is left out"
    assert "knowledge about other genetic" not in text, "no abstract repeat"
    assert "(P < 1 × 10-300), with the A allele increasing the odds" in text
    assert "<italic>" not in text and "</" not in text, "no markup left"
    huge = (
        b"<article><body><sec><p>"
        + b"x" * (MAX_FULL_TEXT + 500)
        + b"</p></sec></body></article>"
    )
    assert len(full_text_from_jats(huge)) == MAX_FULL_TEXT
    assert full_text_from_jats(b"<article><front/></article>") == ""


def test_the_request_cap_stops_acquisition_with_one_warning(tmp_path: Path) -> None:
    many = seed().model_copy(update={"pmids": [str(1000 + n) for n in range(45)]})
    body = fixture("epmc-pmid-2562960.json")
    urls: list[str] = []

    def fetch(url: str) -> tuple[int, bytes]:
        urls.append(url)
        return 200, body

    result = acquire(many, destination=tmp_path, fetch=fetch, limit=6)
    assert len(urls) == len(result.responses) == MAX_REQUESTS
    assert [d.pmid for d in result.documents] == ["2562960"], "deduplicated"
    assert sum("request cap" in w for w in result.warnings) == 1


def test_network_failures_become_warnings(tmp_path: Path) -> None:
    def fetch(url: str) -> tuple[int, bytes]:
        raise OSError("connection refused")

    result = acquire(seed(), destination=tmp_path, fetch=fetch, limit=3)
    assert result.documents == [] and result.associations == []
    assert len(result.responses) == 8, "2 seed papers, 2 trait, 3 term, 1 marker"
    for record in result.responses:
        assert record.error == "OSError: connection refused"
        assert record.status is None and record.path is None
        assert record.sha256 is None and record.elapsed_seconds >= 0
    assert len(result.warnings) == 8
    assert list((tmp_path / "responses").iterdir()) == []


def test_plain_text_strips_markup_but_not_comparisons() -> None:
    assert plain_text("<h4>Background</h4>Alpha &amp; beta<br/>gamma") == (
        "Background Alpha & beta gamma"
    )
    assert plain_text("P<0.05 and OR>2 were seen") == "P<0.05 and OR>2 were seen"
    assert plain_text(None) == ""


def test_a_transient_503_is_retried_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import backend.services.research.acquire as acquire_module

    monkeypatch.setattr(acquire_module, "RETRY_DELAYS", (0, 0))
    calls: list[str] = []
    scripted = answers()

    def flaky(url: str) -> tuple[int, bytes]:
        calls.append(url)
        if calls.count(url) == 1 and url == paper_url("2562960"):
            return 503, b"busy"
        if calls.count(url) <= 2 and url == paper_url("37875790"):
            return 503, b"still busy"  # a busy server: answers on the third try
        return scripted.get(url, NOT_FOUND)

    result = acquire(seed(), destination=tmp_path, fetch=flaky, limit=6)
    first = result.responses[0]
    assert first.status == 200 and first.error is None
    assert calls.count(paper_url("2562960")) == 2
    assert any("HTTP 503, retried once" in w for w in result.warnings)
    assert result.documents[0].pmid == "2562960"
    assert calls.count(paper_url("37875790")) == 3
    assert result.responses[1].status == 200
    assert any("HTTP 503, retried 2 times" in w for w in result.warnings)


def test_a_null_journal_or_an_odd_row_is_a_warning_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row: dict[str, Any] = {
        "pmid": "123",
        "title": "A paper",
        "journalInfo": {"journal": None, "volume": "4"},
    }
    document = document_from_row(row, "search", "001")
    assert document.journal is None and document.volume == "4"

    real = acquire_module.document_from_row

    def fragile(row: dict[str, Any], origin: Any, response_id: str) -> Any:
        if row.get("pmid") == "5":
            raise KeyError("pubYear")
        return real(row, origin, response_id)

    monkeypatch.setattr(acquire_module, "document_from_row", fragile)
    body = (
        b'{"resultList": {"result": [{"pmid": "5", "title": "Odd"}, '
        b'{"pmid": "6", "title": "Fine", "journalInfo": {"journal": null}}]}}'
    )
    search = epmc_search_url('TITLE_ABS:"Alcohol Flush Reaction" AND SRC:MED', 6)
    fetch = FakeFetch({search: (200, body)})
    bare = seed().model_copy(
        update={"pmids": [], "rsids": [], "gwas_terms": [], "synonyms": []}
    )
    result = acquire(bare, destination=tmp_path, fetch=fetch, limit=6)
    assert [d.pmid for d in result.documents] == ["6"]
    assert result.documents[0].journal is None
    assert any("PMID 5 was skipped" in w for w in result.warnings)


def marker_row(
    identifier: int, trait: str, mantissa: float, exponent: int, rsid: str = "rs671"
) -> dict[str, Any]:
    return {
        "association_id": identifier,
        "reported_trait": [trait],
        "efo_traits": [{"efo_id": "EFO_9", "efo_trait": trait.lower()}],
        "snp_allele": [{"rs_id": rsid, "effect_allele": "A"}],
        "pvalue_mantissa": mantissa,
        "pvalue_exponent": exponent,
        "accession_id": f"GCST{identifier}",
    }


def test_the_deciding_markers_gwas_rows_are_fetched_by_rsid_and_paged(
    tmp_path: Path,
) -> None:
    """One request by rsID (paged) for the declared effect's marker; only
    genome-wide rows of that marker are kept, whatever their trait. Which of
    them is about the trait is decided by the findings."""
    from backend.services.research.findings import structured_findings

    from . import fakes

    def page(rows: list[dict[str, Any]], number: int, total: int) -> bytes:
        return json.dumps(
            {
                "_embedded": {"associations": rows},
                "page": {"number": number, "totalPages": total},
            }
        ).encode()

    base = f"{GWAS_BASE}/associations?rs_id=rs671&size=200"
    first = [
        marker_row(1, "Alcohol flushing", 2, -30),
        marker_row(2, "Alcohol flushing", 5, -8),  # at the threshold: dropped
        marker_row(3, "Gout", 1, -12),  # another trait: kept, not a hit
    ]
    second = [marker_row(4, "Esophageal cancer", 3, -40)]
    fetch = FakeFetch(
        {
            f"{GWAS_BASE}/associations?rs_id=rs671&page=0&size=200": (
                200,
                page(first, 0, 2),
            ),
            f"{GWAS_BASE}/associations?rs_id=rs671&page=1&size=200": (
                200,
                page(second, 1, 2),
            ),
        }
    )
    declared = seed().model_copy(
        update={"pmids": [], "gwas_terms": [], "effect": fakes.effect()}
    )
    result = acquire(declared, destination=tmp_path, fetch=fetch, limit=6)
    assert base.split("?")[0] in fetch.urls[1]
    assert [a.association_id for a in result.marker_associations] == ["1", "3", "4"]
    assert result.marker_gwas_failed is False
    _, findings = structured_findings(declared, result, fakes.resolved())
    hits = [f for f in findings if f.locator.startswith("GWAS Catalog association")]
    assert [(f.locator.split(",")[0], f.support) for f in hits] == [
        ("GWAS Catalog association 1", "supports")
    ], "only the row about the trait becomes a finding"

    failing = FakeFetch({})  # every request answers 404
    result = acquire(declared, destination=tmp_path / "x", fetch=failing, limit=6)
    assert result.marker_gwas_failed is True and result.marker_associations == []
