"""Acquisition from the GWAS Catalog and Europe PMC (Stage 2 acquisition subagent).

Contract used by ``run.py``::

    acquire(seed, *, destination, fetch, limit) -> Acquisition

- Every response is saved byte for byte under ``destination/responses/`` with
  its SHA-256 in a ``SavedResponse``; the run folder is the replay input.
- Seed PMIDs are fetched first (Europe PMC core metadata; full text XML for open
  access papers), then GWAS ontology terms, associations and their studies and
  papers, then a bounded title/abstract search per seed name and synonym.
- Network failures become warnings and empty results, never exceptions."""

import hashlib
import html
import json
import re
import time
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode
from xml.etree import ElementTree

from .types import Acquisition, Document, Fetch, GwasAssociation, SavedResponse, Seed

GWAS_BASE = "https://www.ebi.ac.uk/gwas/rest/api/v2"
EPMC_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
MAX_REQUESTS = 40
MAX_TRAITS = 3  # ontology matches followed into associations
MAX_SYNONYMS = 2  # literature searches beyond the trait name
MAX_RSID_SEARCHES = 3  # literature searches by seed marker
TRANSIENT_STATUSES = (429, 502, 503, 504)
RETRY_DELAY = 2.0  # seconds before the single retry
MAX_FULL_TEXT = 60_000  # characters of body text kept per paper
TAGS = re.compile(r"</?[A-Za-z][^<>]*>")  # markup, but not "p<0.05" or "OR>2"
RSID = re.compile(r"rs\d+", re.IGNORECASE)
EFO_ID = re.compile(r"[A-Za-z]+_\d+")
ACCESSION = re.compile(r"GCST\d+")

Origin = Literal["seed", "gwas", "search"]


def acquire(
    seed: Seed, *, destination: Path, fetch: Fetch, limit: int = 10
) -> Acquisition:
    session = _Session(destination, fetch, limit)
    for pmid in dict.fromkeys(seed.pmids):
        document = session.paper(pmid, "seed", f"seed paper PMID {pmid}")
        if document is not None and document.open_access and document.pmcid:
            session.full_text(document)
    session.gwas(seed)
    session.search(seed)
    return session.acquisition


def epmc_search_url(query: str, page_size: int) -> str:
    return f"{EPMC_BASE}/search?" + urlencode(
        {"query": query, "format": "json", "resultType": "core", "pageSize": page_size}
    )


class _Session:
    """One acquisition: the fetch, the run folder and what was collected so far."""

    def __init__(self, destination: Path, fetch: Fetch, limit: int) -> None:
        self.destination = destination
        self.fetch = fetch
        self.limit = max(1, limit)
        self.acquisition = Acquisition()
        self.documents: dict[str, Document] = {}  # by PMID, in arrival order
        self.capped = False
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
            if status in TRANSIENT_STATUSES:
                # One retry after a pause: Europe PMC answers 503 to short bursts.
                time.sleep(RETRY_DELAY)
                first = status
                status, raw = self.fetch(url)
                self.warn(f"{record.id} ({reason}): HTTP {first}, retried once")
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
        associations: dict[str, GwasAssociation] = {}
        for efo_id, label in list(traits.items())[:MAX_TRAITS]:
            remaining = self.limit - len(associations)
            if remaining <= 0:
                break
            query = urlencode(
                {
                    "efo_id": efo_id,
                    "show_child_trait": "false",
                    "page": 0,
                    "size": remaining,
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
            for row in rows[:remaining]:
                try:
                    association = association_from_row(row, efo_id, response_id)
                except Exception as error:  # one odd row is a warning, never a crash
                    self.warn(
                        f"{response_id}: an association row was skipped "
                        f"({type(error).__name__}: {error})"[:500]
                    )
                    continue
                if association is not None:
                    associations.setdefault(association.association_id, association)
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
        for pmid in dict.fromkeys(a.pmid for a in associations.values()):
            if pmid is not None:
                self.paper(pmid, "gwas", f"GWAS paper PMID {pmid}")

    def study_sample(self, accession: str) -> str | None:
        _, data = self.get_json(
            f"{GWAS_BASE}/studies/{accession}", f"GWAS study {accession}"
        )
        sample = _text(data.get("initial_sample_size")) if data is not None else ""
        return sample or None

    # -- literature search ------------------------------------------------

    def search(self, seed: Seed) -> None:
        """Title/abstract searches for the name and synonyms, then one search per
        seed marker: the classic single-gene traits are found by rsID, not by an
        ontology term."""
        terms: dict[str, str] = {}
        for term in [seed.name, *seed.synonyms[:MAX_SYNONYMS]]:
            terms.setdefault(term.casefold(), term)
        queries = {
            term: f'TITLE_ABS:"{_quote(term)}" AND SRC:MED' for term in terms.values()
        }
        for rsid in seed.rsids[:MAX_RSID_SEARCHES]:
            queries[rsid] = f'"{rsid}" AND SRC:MED'
        for term, query in queries.items():
            url = epmc_search_url(query, self.limit)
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
