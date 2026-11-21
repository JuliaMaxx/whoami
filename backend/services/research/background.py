"""Background for the drafting prompt: what the genes do and what people notice.

Contract used by ``run.py``::

    background(seed, gene, snippets, fetch) -> (Background, warnings)
    cached(fetch, folder) -> Fetch

- **Genes.** The NCBI Gene summary of the marker's gene and of one more gene
  (``other_gene``): a gene symbol from the seed's keywords that the snippets
  name (LCT for lactose, whose marker sits in MCM6), else a symbol the
  snippets name at least twice (OCA2 for eye colour). Two requests per gene:
  a search for the human gene by symbol, then its summary.
- **Everyday.** The trait's Wikipedia article: the first of the trait's name
  and synonyms that is an article title, else the best search hit. Its intro
  and the sections about what people notice (signs, symptoms, prevalence,
  society, names) are kept, up to ``MAX_EVERYDAY`` characters. The prompt
  uses it for real-life detail, never as a source to cite.

Every request goes through ``fetch``, so the run saves it and a replay reads
it again offline; ``cached`` keeps good answers on disk
(``curation/cache/background``), so drafting the same trait again asks NCBI
and Wikipedia nothing. A failed request leaves
that part empty and becomes a warning; it never stops the run."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .types import Background, Fetch, Seed

NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php?format=json&formatversion=2"
MAX_TITLES = 3  # names tried as article titles before searching
MAX_INTRO = 1200  # characters of the article's intro
MAX_SECTION = 600  # characters of each everyday section
MAX_EVERYDAY = 3200  # characters of everyday text in all
# Section titles about what people notice, not about labs, history or treatment.
EVERYDAY = re.compile(
    r"sign|symptom|preval|epidemiol|societ|cultur|name|terminolog|variation|"
    r"change|classif|type",
    re.IGNORECASE,
)
SYMBOL = re.compile(r"^[A-Z][A-Z0-9]{1,9}$")  # LCT, OCA2, TAS2R38
SYMBOL_WITH_DIGIT = re.compile(r"\b[A-Z]{2,}[0-9][A-Z0-9]*\b")  # OCA2, SLC45A2
HEADING = re.compile(r"\n(=+ [^=\n]+ =+)\n")


def background(
    seed: Seed, gene: str | None, snippets: list[str], fetch: Fetch
) -> tuple[Background, list[str]]:
    found, warnings = Background(), []
    other = other_gene(seed, gene, snippets)
    for symbol in [name for name in (gene, other) if name]:
        try:
            summary = gene_summary(symbol, fetch)
        except (OSError, ValueError, KeyError, IndexError) as error:
            warnings.append(f"NCBI Gene summary of {symbol} failed: {error}")
            continue
        if summary:
            found.genes[symbol] = summary
    try:
        found.wiki_title, found.everyday = wikipedia(seed, fetch)
    except (OSError, ValueError, KeyError, IndexError) as error:
        warnings.append(f"Wikipedia text for {seed.name!r} failed: {error}")
    return found, warnings


def other_gene(seed: Seed, gene: str | None, snippets: list[str]) -> str | None:
    """A keyword gene symbol the snippets name, else the other symbol (with a
    digit) they name most, if at least twice."""
    text = " ".join(snippets)
    for keyword in seed.keywords:
        if (
            SYMBOL.match(keyword)
            and keyword != gene
            and re.search(rf"\b{re.escape(keyword)}\b", text)
        ):
            return keyword
    counts = Counter(
        symbol
        for sentence in snippets
        for symbol in set(SYMBOL_WITH_DIGIT.findall(sentence))
        if symbol != gene
    )
    best = counts.most_common(1)
    return best[0][0] if best and best[0][1] >= 2 else None


def gene_summary(symbol: str, fetch: Fetch) -> str:
    """NCBI Gene's summary of the human gene ``symbol``, or "" if it has none."""
    term = quote(f"{symbol}[sym] AND human[orgn]")
    found = _json(fetch(f"{NCBI}/esearch.fcgi?db=gene&retmode=json&term={term}"))
    ids = found["esearchresult"]["idlist"]
    if not ids:
        return ""
    summary = _json(fetch(f"{NCBI}/esummary.fcgi?db=gene&retmode=json&id={ids[0]}"))
    return str(summary["result"][ids[0]].get("summary", "")).strip()


def wikipedia(seed: Seed, fetch: Fetch) -> tuple[str, str]:
    """The article's title and its everyday text, or ("", "")."""
    for name in [seed.name, *seed.synonyms][:MAX_TITLES]:
        title, article = _article(name, fetch)
        if article:
            return title, everyday_text(article)
    search = _json(
        fetch(
            f"{WIKIPEDIA}&action=query&list=search&srlimit=1&srsearch={quote(seed.name)}"
        )
    )
    hits = search["query"]["search"]
    if not hits:
        return "", ""
    title, article = _article(hits[0]["title"], fetch)
    return title, everyday_text(article)


def _article(title: str, fetch: Fetch) -> tuple[str, str]:
    """The plain text of the article ``title`` (redirects followed), or ""."""
    page = _json(
        fetch(
            f"{WIKIPEDIA}&action=query&prop=extracts&explaintext=1&redirects=1"
            f"&titles={quote(title)}"
        )
    )["query"]["pages"][0]
    if page.get("missing"):
        return title, ""
    return page.get("title", title), page.get("extract", "")


def everyday_text(article: str) -> str:
    """The intro and the everyday sections of a plain-text article."""
    parts = HEADING.split(article)
    text = cut_at_word(" ".join(parts[0].split()), MAX_INTRO)
    for heading, body in zip(parts[1::2], parts[2::2]):
        title = heading.strip("= ")
        body = " ".join(body.split())
        if not body or not EVERYDAY.search(title):
            continue
        section = f"{title}: {cut_at_word(body, MAX_SECTION)}"
        if len(text) + len(section) > MAX_EVERYDAY:
            break
        text += "\n\n" + section
    return text


def cut_at_word(text: str, limit: int) -> str:
    """``text`` cut to at most ``limit`` characters at the end of a word
    ("induces effects simila" becomes "induces effects"); a single word
    longer than the limit is cut where the limit falls."""
    if len(text) <= limit:
        return text
    cut = text[: limit + 1].rsplit(" ", 1)[0] if " " in text[:limit] else ""
    return cut.rstrip() or text[:limit]


def cached(fetch: Fetch, folder: Path) -> Fetch:
    """``fetch`` that keeps every good answer in ``folder``, by its URL."""

    def get(url: str) -> tuple[int, bytes]:
        path = folder / f"{hashlib.sha256(url.encode('utf-8')).hexdigest()[:24]}.json"
        if path.is_file():
            return 200, path.read_bytes()
        status, body = fetch(url)
        if status == 200:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        return status, body

    return get


def _json(answer: tuple[int, bytes]) -> Any:
    status, body = answer
    if status != 200:
        raise OSError(f"HTTP {status}")
    return json.loads(body)
