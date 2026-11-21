import json
from pathlib import Path

from backend.services.research.background import (
    background,
    cached,
    cut_at_word,
    everyday_text,
    other_gene,
)

from . import fakes

ARTICLE = (
    "Alcohol flush reaction is a condition in which the face turns red.\n\n"
    "== Signs and symptoms ==\nNausea, headache and a fast heart rate.\n\n"
    "== Laboratory methods ==\nGenotyping by PCR.\n\n"
    "== Prevalence ==\nCommon in East Asia."
)


def page(title: str, extract: str | None) -> bytes:
    found: dict[str, object] = (
        {"title": title, "extract": extract} if extract else {"missing": True}
    )
    return json.dumps({"query": {"pages": [found]}}).encode()


def answers(url: str) -> tuple[int, bytes]:
    if "esearch" in url:
        return 200, json.dumps({"esearchresult": {"idlist": ["217"]}}).encode()
    if "esummary" in url:
        summary = {"result": {"217": {"summary": "ALDH2 clears acetaldehyde."}}}
        return 200, json.dumps(summary).encode()
    if "titles=Alcohol%20Flush%20Reaction" in url:
        return 200, page("Alcohol flush reaction", ARTICLE)  # a redirect
    raise OSError(f"{url}: unexpected")


def test_other_gene_prefers_a_keyword_the_snippets_name() -> None:
    seed = fakes.seed().model_copy(update={"keywords": ["lactose", "LCT", "MCM6"]})
    sentences = ["The MCM6 variant controls LCT expression in the gut."]
    assert other_gene(seed, "MCM6", sentences) == "LCT"  # no digit, from keywords


def test_other_gene_falls_back_to_a_symbol_named_twice() -> None:
    seed = fakes.seed().model_copy(update={"keywords": []})
    sentences = [
        "The HERC2 variant lowers OCA2 expression.",
        "OCA2 makes a pigment transporter; SLC45A2 also matters.",
    ]
    assert other_gene(seed, "HERC2", sentences) == "OCA2"
    assert other_gene(seed, "HERC2", sentences[:1]) is None  # named once only


def test_everyday_text_keeps_the_intro_and_the_everyday_sections() -> None:
    text = everyday_text(ARTICLE)
    assert text.startswith("Alcohol flush reaction is a condition")
    assert "Signs and symptoms: Nausea" in text
    assert "Prevalence: Common in East Asia." in text
    assert "PCR" not in text  # a lab-methods section is left out


def test_long_text_is_cut_at_the_end_of_a_word() -> None:
    """The alcohol run of 2026-11-19 sent "... induces effects simila"."""
    assert cut_at_word("Disulfiram induces effects similar", 29) == (
        "Disulfiram induces effects"
    )
    assert cut_at_word("one two three", 7) == "one two", "a space right after"
    assert cut_at_word("one two", 50) == "one two"
    assert cut_at_word("Supercalifragilistic", 5) == "Super", "one long word"
    assert cut_at_word("abcde fgh", 5) == "abcde", "the limit right before a space"
    assert cut_at_word("abc", 0) == ""
    # "pigmentation " is 13 characters, so a plain slice at 600 ends mid-word.
    body = " ".join(["pigmentation"] * 100)
    section = everyday_text(f"Intro.\n\n== Prevalence ==\n{body}")
    assert section.endswith(" pigmentation"), "a section is cut at a word too"


def test_background_collects_genes_and_wikipedia() -> None:
    found, warnings = background(fakes.seed(), "ALDH2", [], answers)
    assert found.genes == {"ALDH2": "ALDH2 clears acetaldehyde."}
    assert found.wiki_title == "Alcohol flush reaction"
    assert "fast heart rate" in found.everyday
    assert warnings == []


def test_wikipedia_falls_back_to_search_when_no_name_is_a_title() -> None:
    def search_only(url: str) -> tuple[int, bytes]:
        if "list=search" in url:
            hits = {"query": {"search": [{"title": "Flushing (physiology)"}]}}
            return 200, json.dumps(hits).encode()
        if "titles=Flushing" in url:
            return 200, page("Flushing (physiology)", "Flushing is reddening.")
        if "prop=extracts" in url:
            return 200, page("", None)  # no article of that name
        return answers(url)

    found, _ = background(fakes.seed(), "ALDH2", [], search_only)
    assert found.wiki_title == "Flushing (physiology)"
    assert found.everyday == "Flushing is reddening."


def test_a_failed_request_is_a_warning_not_a_crash() -> None:
    def down(url: str) -> tuple[int, bytes]:
        raise OSError("offline")

    found, warnings = background(fakes.seed(), "ALDH2", [], down)
    assert found.genes == {} and found.everyday == ""
    assert len(warnings) == 2  # the gene and Wikipedia


def test_cached_keeps_good_answers_only(tmp_path: Path) -> None:
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, bytes]:
        calls.append(url)
        return (200, b"ok") if url.endswith("good") else (503, b"busy")

    get = cached(fetch, tmp_path)
    assert get("https://x/good") == (200, b"ok")
    assert get("https://x/good") == (200, b"ok")
    assert get("https://x/bad") == (503, b"busy")
    assert get("https://x/bad") == (503, b"busy")
    assert calls == ["https://x/good", "https://x/bad", "https://x/bad"]
