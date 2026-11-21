"""Acquisition from the GWAS Catalog and Europe PMC.

Contract used by ``run.py``::

    acquire(seed, *, destination, fetch, limit) -> Acquisition

- Every response is saved byte for byte under ``destination/responses/`` with
  its SHA-256 in a ``SavedResponse``; the run folder is the replay input.
- Seed PMIDs are fetched first (Europe PMC core metadata; full text XML for open
  access papers), then every genome-wide GWAS row of the declared effect's
  marker (``marker_gwas``, by rsID), then one search per seed marker (with a
  trait word in title or abstract, most cited first) and a bounded
  title/abstract search per seed name and synonym, then GWAS ontology terms,
  associations and their studies, and last the papers of the GWAS rows.
- Only genome-wide significant GWAS rows (p < 5e-8) are kept, strongest first.
- Network failures become warnings and empty results, never exceptions."""

import hashlib
import html
import json
import re
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode
from xml.etree import ElementTree

from .phenotype import DIRECTION_WORDS, phrase_words
from .types import Acquisition, Document, Fetch, GwasAssociation, SavedResponse, Seed

GWAS_BASE = "https://www.ebi.ac.uk/gwas/rest/api/v2"
EPMC_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
MAX_REQUESTS = 40
MAX_TRAITS = 3  # ontology matches followed into associations
MAX_SYNONYMS = 2  # literature searches beyond the trait name
MAX_RSID_SEARCHES = 3  # literature searches by seed marker
TRANSIENT_STATUSES = (429, 502, 503, 504)
RETRY_DELAYS = (2.0, 10.0)  # seconds before each retry of a busy server
MAX_RETRIES = 4  # retries per run: a server that stays busy is not waited for
MAX_FULL_TEXT = 60_000  # characters of body text kept per paper
MAX_LABEL_WORDS = 2  # loose GWAS label searches in a discovery run
MAX_LABELS = 10  # labels kept per such search
GWAS_PAGE_SIZE = 50  # association rows asked per trait; filtered and sorted here
GENOME_WIDE = Decimal("5e-8")  # p-values at or above this are not kept
CITED_FIRST = "CITED desc"  # Europe PMC sort for the searches by marker
TAGS = re.compile(r"</?[A-Za-z][^<>]*>")  # markup, but not "p<0.05" or "OR>2"
RSID = re.compile(r"rs\d+", re.IGNORECASE)
EFO_ID = re.compile(r"[A-Za-z]+_\d+")
ACCESSION = re.compile(r"GCST\d+")
WORD = re.compile(r"[a-z0-9]+")  # "cyp1a2" stays one word, a gene symbol
# Words of a trait name that say nothing about what is measured.
STOP_WORDS = frozenset(
    "ability speed response perception processing reaction type level".split()
)
MARKER_PAGE_SIZE = 200  # association rows per page of a search by rsID
MAX_MARKER_PAGES = 3  # rs12913832 has 269 rows: two pages

Origin = Literal["seed", "gwas", "search"]


def acquire(
    seed: Seed,
    *,
    destination: Path,
    fetch: Fetch,
    limit: int = 20,
    discover: bool = False,
) -> Acquisition:
    """Seed papers, GWAS rows and literature searches; a discovery run also
    looks up GWAS Catalog trait labels for the curator to choose from."""
    session = _Session(destination, fetch, limit)
    for pmid in seed.paper_pmids:
        document = session.paper(pmid, "seed", f"seed paper PMID {pmid}")
        if document is not None and document.open_access and document.pmcid:
            session.full_text(document)
    if seed.effect is not None and not discover:
        session.marker_gwas(seed.effect.rsid)
    session.search(seed)
    session.gwas(seed)
    session.gwas_papers()
    if discover:
        session.gwas_labels(seed)
    return session.acquisition


def label_words(seed: Seed) -> list[str]:
    """The words the trait's names share most ("caffeine" in "Caffeine
    Processing Speed", "caffeine metabolism", "coffee metabolism"): a loose
    GWAS Catalog search by them finds labels such as "caffeine measurement"."""
    counts: dict[str, int] = {}
    for name in (seed.name, *seed.synonyms):
        for word in dict.fromkeys(phrase_words(name)):
            if len(word) > 3 and word not in DIRECTION_WORDS:
                counts[word] = counts.get(word, 0) + 1
    return sorted(counts, key=lambda word: -counts[word])[:MAX_LABEL_WORDS]


def epmc_search_url(query: str, page_size: int, sort: str | None = None) -> str:
    params: dict[str, str | int] = {
        "query": query,
        "format": "json",
        "resultType": "core",
        "pageSize": page_size,
    }
    if sort:
        params["sort"] = sort
    return f"{EPMC_BASE}/search?" + urlencode(params)


def search_names(seed: Seed) -> list[str]:
    """The trait's name and its first synonyms, without case duplicates: the
    phrases every literature search uses."""
    names: dict[str, str] = {}
    for term in [seed.name, *seed.synonyms[:MAX_SYNONYMS]]:
        names.setdefault(term.casefold(), term)
    return list(names.values())


def trait_words(seed: Seed) -> list[str]:
    """The words of four letters or more in the trait's name and synonyms,
    minus a short stop list: "Lactose Digestion Ability" gives "lactose" and
    "digestion". Gene symbols are not among them (nearly every rs762551 paper
    names CYP1A2, whatever it studies)."""
    words: list[str] = []
    for phrase in (seed.name, *seed.synonyms):
        for word in WORD.findall(phrase.casefold()):
            if word.isalpha() and len(word) >= 4 and word not in STOP_WORDS:
                words.append(word)
    return list(dict.fromkeys(words))


def names_trait_word(text: str, words: list[str]) -> bool:
    """The text uses one of the trait words as a word ("lactose-free" counts,
    "lactoserum" does not)."""
    return any(
        re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE) for word in words
    )


def rsid_query(rsid: str, words: list[str]) -> str:
    """``"rs4988235" AND TITLE_ABS:(lactose OR digestion) AND SRC:MED``:
    papers that name the marker and a trait word in their title or abstract,
    not every paper that genotyped the marker for something else. Words, not
    the exact name: Europe PMC has no paper for "Caffeine Processing Speed"."""
    query = f'"{_quote(rsid)}"'
    if words:
        query += " AND TITLE_ABS:(" + " OR ".join(words) + ")"
    return f"{query} AND SRC:MED"


class _Session:
    """One acquisition: the fetch, the run folder and what was collected so far."""

    def __init__(self, destination: Path, fetch: Fetch, limit: int) -> None:
        self.destination = destination
        self.fetch = fetch
        self.limit = max(1, limit)
        self.acquisition = Acquisition()
        self.documents: dict[str, Document] = {}  # by PMID, in arrival order
        self.capped = False
        self.retries = 0  # retries of busy answers so far, at most MAX_RETRIES
        (destination / "responses").mkdir(parents=True, exist_ok=True)

    def warn(self, message: str) -> None:
        self.acquisition.warnings.append(message)

    # -- requests ---------------------------------------------------------

    def request(
        self, url: str, reason: str, suffix: str = "json"
    ) -> tuple[str, bytes | None]:
        """GET through ``fetch``, save the bytes and record the response.

        Returns the response id and the body; the body is None when the
        request failed, answered with another status or hit the cap."""
        responses = self.acquisition.responses
        if len(responses) >= MAX_REQUESTS:
            if not self.capped:
                self.capped = True
                self.warn(
                    f"request cap of {MAX_REQUESTS} reached; later requests were "
                    f"skipped (first skipped: {reason})"
                )
            return "", None
        record = SavedResponse(
            id=f"{len(responses) + 1:03d}", url=url, reason=reason, elapsed_seconds=0
        )
        responses.append(record)
        tick = time.perf_counter()
        try:
            status, raw = self.fetch(url)
            # Europe PMC answers 503 to bursts and when busy: retry after
            # growing pauses, within a budget per run so a server that stays
            # busy costs seconds, not minutes.
            for retry, delay in enumerate(RETRY_DELAYS, 1):
                if status not in TRANSIENT_STATUSES or self.retries >= MAX_RETRIES:
                    break
                self.retries += 1
                time.sleep(delay)
                first = status
                status, raw = self.fetch(url)
                times = "once" if retry == 1 else f"{retry} times"
                self.warn(f"{record.id} ({reason}): HTTP {first}, retried {times}")
        except Exception as error:  # a failed request is a warning, never a crash
            record.elapsed_seconds = round(time.perf_counter() - tick, 3)
            record.error = f"{type(error).__name__}: {error}"[:500]
            self.warn(f"{record.id} ({reason}): {record.error}")
            return record.id, None
        record.elapsed_seconds = round(time.perf_counter() - tick, 3)
        record.status = status
        record.path = f"responses/{record.id}.{suffix}"
        record.sha256 = hashlib.sha256(raw).hexdigest()
        (self.destination / record.path).write_bytes(raw)
        if status != 200:
            record.error = f"HTTP {status}"
            self.warn(f"{record.id} ({reason}): HTTP {status}")
            return record.id, None
        return record.id, raw

    def get_json(self, url: str, reason: str) -> tuple[str, dict[str, Any] | None]:
        response_id, raw = self.request(url, reason)
        if raw is None:
            return response_id, None
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self.warn(f"{response_id} ({reason}): the body is not a JSON object")
            return response_id, None
        return response_id, data

    # -- Europe PMC -------------------------------------------------------

    def paper(self, pmid: str, origin: Origin, reason: str) -> Document | None:
        """The Europe PMC record of one PMID; a known paper is not fetched again."""
        if pmid in self.documents:
            return self.documents[pmid]
        url = epmc_search_url(f"EXT_ID:{pmid} AND SRC:MED", 1)
        response_id, data = self.get_json(url, reason)
        if data is None:
            return None
        rows = _results(data)
        if not rows:
            self.warn(f"{response_id}: PMID {pmid} is not in Europe PMC")
            return None
        return self.add_document(rows[0], origin, response_id)

    def add_document(
        self, row: dict[str, Any], origin: Origin, response_id: str
    ) -> Document | None:
        """Keep a search result; a paper seen before keeps its first origin."""
        pmid = _text(row.get("pmid"))
        if not pmid.isdigit():
            self.warn(f"{response_id}: a result without a PMID was skipped")
            return None
        known = self.documents.get(pmid)
        if known is not None:
            if response_id not in known.response_ids:
                known.response_ids.append(response_id)
            return known
        try:
            document = document_from_row(row, origin, response_id)
        except Exception as error:  # one odd row is a warning, never a crash
            self.warn(
                f"{response_id}: PMID {pmid} was skipped, its record could not be "
                f"read ({type(error).__name__}: {error})"[:500]
            )
            return None
        self.documents[pmid] = document
        self.acquisition.documents.append(document)
        return document

    def full_text(self, document: Document) -> None:
        response_id, raw = self.request(
            f"{EPMC_BASE}/{document.pmcid}/fullTextXML",
            f"full text {document.pmcid} (PMID {document.pmid})",
            suffix="xml",
        )
        if raw is None:
            return
        try:
            text = full_text_from_jats(raw)
        except ElementTree.ParseError as error:
            self.warn(f"{response_id}: the full text XML could not be parsed: {error}")
            return
        if not text:
            self.warn(f"{response_id}: the full text has no body paragraphs")
            return
        document.full_text = text
        document.response_ids.append(response_id)

    # -- GWAS Catalog -----------------------------------------------------

    def gwas(self, seed: Seed) -> None:
        traits: dict[str, str] = {}  # EFO id -> label, in arrival order
        for term in seed.gwas_terms:
            query = urlencode({"efo_trait": term, "page": 0, "size": MAX_TRAITS})
            response_id, data = self.get_json(
                f"{GWAS_BASE}/efo-traits?{query}", f"GWAS trait search {term!r}"
            )
            if data is None:
                continue
            matches = [
                (efo_id, label)
                for efo_id, label in _traits(data)
                if term.casefold() in label.casefold()
            ]
            if not matches:
                self.warn(f"{response_id}: no GWAS Catalog trait matches {term!r}")
            for efo_id, label in matches:
                traits.setdefault(efo_id, label)
        # Every row of every trait, then only the significant ones, strongest
        # first: sorting here does not depend on the API's sort parameters.
        candidates: dict[str, tuple[Decimal, GwasAssociation]] = {}
        dropped = 0
        for efo_id, label in list(traits.items())[:MAX_TRAITS]:
            query = urlencode(
                {
                    "efo_id": efo_id,
                    "show_child_trait": "false",
                    "page": 0,
                    "size": GWAS_PAGE_SIZE,
                }
            )
            response_id, data = self.get_json(
                f"{GWAS_BASE}/associations?{query}",
                f"GWAS associations for {efo_id} ({label})",
            )
            if data is None:
                continue
            rows = _rows(data, "associations")
            if not rows:
                self.warn(f"{response_id}: no associations for {efo_id} ({label})")
            for row in rows:
                try:
                    association = association_from_row(row, efo_id, response_id)
                except Exception as error:  # one odd row is a warning, never a crash
                    self.warn(
                        f"{response_id}: an association row was skipped "
                        f"({type(error).__name__}: {error})"[:500]
                    )
                    continue
                if association is None:
                    continue
                p = p_value_number(row)
                if p is None or p >= GENOME_WIDE:
                    dropped += 1
                    continue
                candidates.setdefault(association.association_id, (p, association))
        if dropped:
            self.warn(
                f"{dropped} GWAS association row(s) dropped: p-value missing or not "
                f"below {GENOME_WIDE:.0e}"
            )
        ranked = sorted(candidates.values(), key=lambda item: item[0])
        associations = {a.association_id: a for _, a in ranked[: self.limit]}
        self.acquisition.associations.extend(associations.values())
        accessions = [a.study_accession for a in associations.values()]
        samples = {
            accession: self.study_sample(accession)
            for accession in dict.fromkeys(accessions)
            if accession is not None
        }
        for association in associations.values():
            if association.study_accession is not None:
                association.sample = samples[association.study_accession]

    def marker_gwas(self, rsid: str) -> None:
        """Every genome-wide significant GWAS Catalog row of the deciding
        marker, whatever its trait (paged: rs12913832 has 269 rows). Which
        rows are about the trait is decided later. A failed page marks the
        lookup as failed, so the evidence level falls back to the papers."""
        found: dict[str, GwasAssociation] = {}
        for page in range(MAX_MARKER_PAGES):
            query = urlencode({"rs_id": rsid, "page": page, "size": MARKER_PAGE_SIZE})
            response_id, data = self.get_json(
                f"{GWAS_BASE}/associations?{query}",
                f"GWAS associations of {rsid} (page {page + 1})",
            )
            if data is None:
                self.acquisition.marker_gwas_failed = True
                break
            for row in _rows(data, "associations"):
                efo: Any = next(iter(row.get("efo_traits") or []), None)
                efo_id = str(efo.get("efo_id", "")) if isinstance(efo, dict) else ""
                try:
                    association = association_from_row(row, efo_id, response_id)
                except Exception:  # one odd row is skipped, never a crash
                    continue
                p = p_value_number(row)
                if association is None or p is None or p >= GENOME_WIDE:
                    continue
                if association.rsid == rsid.lower():
                    found.setdefault(association.association_id, association)
            info = data.get("page")
            pages = info.get("totalPages") if isinstance(info, dict) else None
            if not isinstance(pages, int) or page + 1 >= pages:
                break
        self.acquisition.marker_associations = list(found.values())

    def gwas_papers(self) -> None:
        """The papers of the kept GWAS rows; one a search already found is not
        fetched again."""
        rows = self.acquisition.associations
        for pmid in dict.fromkeys(a.pmid for a in rows):
            if pmid is not None:
                self.paper(pmid, "gwas", f"GWAS paper PMID {pmid}")

    def gwas_labels(self, seed: Seed) -> None:
        """GWAS Catalog trait labels containing the trait's main words, minus
        the terms the seed already searches."""
        known = {term.casefold() for term in seed.gwas_terms}
        labels: list[str] = []
        for word in label_words(seed):
            query = urlencode({"efo_trait": word, "page": 0, "size": MAX_LABELS})
            _, data = self.get_json(
                f"{GWAS_BASE}/efo-traits?{query}", f"GWAS trait labels for {word!r}"
            )
            if data is not None:
                labels += [label for _, label in _traits(data)]
        self.acquisition.gwas_labels = [
            label for label in dict.fromkeys(labels) if label.casefold() not in known
        ]

    def study_sample(self, accession: str) -> str | None:
        _, data = self.get_json(
            f"{GWAS_BASE}/studies/{accession}", f"GWAS study {accession}"
        )
        sample = _text(data.get("initial_sample_size")) if data is not None else ""
        return sample or None

    # -- literature search ------------------------------------------------

    def search(self, seed: Seed) -> None:
        """One search per seed marker together with the trait's names, most
        cited first (the classic single-gene traits are found by rsID, not by
        an ontology term), then title/abstract searches for the names."""
        names = search_names(seed)
        words = trait_words(seed)
        queries: dict[str, tuple[str, str | None]] = {
            rsid: (rsid_query(rsid, words), CITED_FIRST)
            for rsid in seed.marker_rsids[:MAX_RSID_SEARCHES]
        }
        for term in names:
            queries.setdefault(term, (f'TITLE_ABS:"{_quote(term)}" AND SRC:MED', None))
        for term, (query, sort) in queries.items():
            url = epmc_search_url(query, self.limit, sort)
            response_id, data = self.get_json(url, f"literature search {term!r}")
            if data is None:
                continue
            rows = _results(data)
            if not rows:
                self.warn(f"{response_id}: no papers found for {term!r}")
            for row in rows[: self.limit]:
                self.add_document(row, "search", response_id)


# -- parsing ----------------------------------------------------------------


def _quote(term: str) -> str:
    return term.replace("\\", "\\\\").replace('"', '\\"')


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def plain_text(value: object) -> str:
    """HTML tags removed, entities decoded, whitespace collapsed."""
    return " ".join(html.unescape(TAGS.sub(" ", _text(value))).split())


def _results(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Europe PMC ``resultList.result`` rows."""
    result = data.get("resultList")
    rows = result.get("result") if isinstance(result, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _rows(data: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """GWAS Catalog ``_embedded.<name>`` rows; an empty page has no ``_embedded``."""
    embedded = data.get("_embedded")
    rows = embedded.get(name) if isinstance(embedded, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _traits(data: dict[str, Any]) -> list[tuple[str, str]]:
    pairs = []
    for row in _rows(data, "efo_traits"):
        efo_id, label = row.get("efo_id"), row.get("efo_trait")
        if isinstance(efo_id, str) and EFO_ID.fullmatch(efo_id):
            if isinstance(label, str):
                pairs.append((efo_id, label))
    return pairs


def document_from_row(
    row: dict[str, Any], origin: Origin, response_id: str
) -> Document:
    pmid = _text(row.get("pmid"))
    info = row.get("journalInfo")
    if not isinstance(info, dict):
        info = {}
    journal_info = info.get("journal")  # null in some records
    journal = journal_info.get("title") if isinstance(journal_info, dict) else None
    volume = _text(info.get("volume"))
    return Document(
        id=f"pmid-{pmid}",
        pmid=pmid,
        pmcid=_text(row.get("pmcid")) or None,
        doi=_text(row.get("doi")) or None,
        title=plain_text(row.get("title")) or f"PMID {pmid}",
        authors=plain_text(row.get("authorString")),
        year=_text(row.get("pubYear")) or None,
        journal=plain_text(journal) or None,
        volume=volume or None,
        pages=_text(row.get("pageInfo")) or None,
        abstract=plain_text(row.get("abstractText")),
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        open_access=row.get("isOpenAccess") == "Y",
        cited=cited if isinstance(cited := row.get("citedByCount"), int) else 0,
        origin=origin,
        response_ids=[response_id],
    )


def full_text_from_jats(raw: bytes) -> str:
    """Section titles and paragraphs of the article body, separated by blank
    lines, inline markup stripped, capped at ``MAX_FULL_TEXT`` characters."""
    body = ElementTree.fromstring(raw).find(".//{*}body")
    parts: list[str] = []
    if body is not None:
        _collect(body, parts)
    return "\n\n".join(parts)[:MAX_FULL_TEXT]


def _collect(element: ElementTree.Element, parts: list[str]) -> None:
    name = element.tag.rsplit("}", 1)[-1]  # without a namespace prefix
    if name in ("p", "title"):
        text = " ".join("".join(element.itertext()).split())
        if text:
            parts.append(text)
        return
    for child in element:
        _collect(child, parts)


def association_from_row(
    row: dict[str, Any], efo_id: str, response_id: str
) -> GwasAssociation | None:
    identifier = _text(row.get("association_id"))
    if not identifier:
        return None
    rsid, allele = _snp(row)
    reported = row.get("reported_trait")
    traits = reported if isinstance(reported, list) else [reported]
    efo_trait = next(
        (
            item.get("efo_trait")
            for item in row.get("efo_traits") or []
            if isinstance(item, dict) and item.get("efo_id") == efo_id
        ),
        None,
    )
    accession = _text(row.get("accession_id"))
    pmid = _text(row.get("pubmed_id"))
    genes = row.get("mapped_genes")
    mapped = [_text(g) for g in genes if _text(g)] if isinstance(genes, list) else []
    return GwasAssociation(
        association_id=identifier,
        rsid=rsid,
        effect_allele=allele,
        reported_trait="; ".join(_text(t) for t in traits if _text(t)),
        efo_id=efo_id,
        efo_trait=_text(efo_trait) or None,
        p_value=_p_value(row),
        beta=_beta(row),
        odds_ratio=_text(row.get("or_value")) or None,
        study_accession=accession if ACCESSION.fullmatch(accession) else None,
        pmid=pmid if pmid.isdigit() else None,
        mapped_genes=list(dict.fromkeys(mapped)),
        response_id=response_id,
    )


def _snp(row: dict[str, Any]) -> tuple[str | None, str | None]:
    """The single rsID and effect allele of a row; None for haplotypes,
    interactions and unknown (``?``) alleles."""
    pairs: list[tuple[str, str]] = []
    for item in row.get("snp_allele") or []:
        if isinstance(item, dict):
            pairs.append((_text(item.get("rs_id")), _text(item.get("effect_allele"))))
    if not pairs:
        for item in row.get("snp_effect_allele") or []:
            if isinstance(item, str):
                rsid, _, allele = item.partition("-")
                pairs.append((rsid.strip(), allele.strip()))
    rsids = {rsid.lower() for rsid, _ in pairs if RSID.fullmatch(rsid)}
    if len(rsids) != 1:
        return None, None
    rsid = rsids.pop()
    alleles = {allele.upper() for marker, allele in pairs if marker.lower() == rsid}
    if len(alleles) == 1 and alleles <= {"A", "C", "G", "T"}:
        return rsid, alleles.pop()
    return rsid, None


def p_value_number(row: dict[str, Any]) -> Decimal | None:
    """The row's p-value as an exact number (``2e-2658`` underflows a float):
    from the mantissa and exponent, else from ``p_value``; None when absent."""
    mantissa, exponent = row.get("pvalue_mantissa"), row.get("pvalue_exponent")
    number: Decimal | None = None
    try:
        if isinstance(mantissa, (int, float)) and isinstance(exponent, int):
            number = Decimal(str(mantissa)).scaleb(exponent)
        else:
            value = row.get("p_value")
            if isinstance(value, (int, float, str)) and str(value).strip():
                number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    # NaN would raise on comparison; infinities and negatives are not p-values.
    if number is None or not number.is_finite() or number < 0:
        return None
    return number


def _p_value(row: dict[str, Any]) -> str | None:
    """``2e-13`` from the catalog's mantissa and exponent (``p_value`` itself
    underflows to 0.0 for the strongest associations)."""
    mantissa, exponent = row.get("pvalue_mantissa"), row.get("pvalue_exponent")
    if isinstance(mantissa, (int, float)) and isinstance(exponent, int):
        return f"{mantissa:g}e{exponent}"
    value = row.get("p_value")
    return None if value is None else str(value)


def _beta(row: dict[str, Any]) -> str | None:
    beta = _text(row.get("beta"))
    if beta and beta != "-":
        return beta
    number = row.get("beta_num")
    if number is None:
        return None
    return f"{number} {_text(row.get('beta_direction'))}".strip()
