"""Automatic measures of one draft, kept in ``run.json`` (``metrics``) for the
model comparison of the thesis.

Contract used by ``run.py``::

    measure(entry, record, sources_text, benchmark) -> dict[str, float | str]

- **Size**: sections per layer and in all, words in the sections, words per
  section, and whether every layer reached its fewest sections
  (``draft.SECTION_COUNTS``; one research section when the run had no
  research sentences, as ``draft.prose_schema`` asks).
- **Readability** of the section text: Flesch Reading Ease (higher is easier;
  60-70 is plain English) and the Flesch-Kincaid grade (school years needed).
  Syllables are estimated by counting vowel groups, which is close enough to
  compare drafts with each other.
- **Wording**: jargon words (allele, genotype, rsID, marker, expression, ...)
  and everyday words (feel, notice, drink, face, morning, ...) per 100 words;
  word counts, not meaning.
- **Copying**: the share of eight-word runs of the section text that appear
  word for word in the prompt's sources: the research sentences, the gene
  summaries and the Wikipedia text.
- **Benchmark**: when the trait has a hand-written entry, the draft's sections
  and words as a share of it.
- **Speed**, from the calls the model really answered (a reply read from
  the cache took no model time and only counts in ``cached_calls``): the
  seconds of all calls of the draft (the main call, the rewrite and the
  headline re-ask: the time to a draft), the tokens read (every prompt sent,
  re-sent prompts included) and written, the writing speed of the main call
  (Ollama's own writing time; other servers: the whole call), Ollama's
  loading, prompt-reading and writing seconds, and how much of the model sat
  on the GPU (added by ``run.py``). A run whose model failed and fell back to
  the template gets ``model_failed`` instead.

These are measures to compare drafts, not grades: the human ratings
(``curation/model-ratings.csv``) judge accuracy and interest."""

import json
import platform
import re
from urllib.request import urlopen

from backend.models.trait import TraitEntry

from .draft import SECTION_COUNTS
from .types import RunRecord

COPY_RUN = 8  # words in a run that counts as copied
JARGON = re.compile(
    r"\b(?:alleles?|genotypes?|phenotypes?|rs\d+|markers?|loci|locus|"
    r"polymorphisms?|SNPs?|expression|transcription|heterozygous|homozygous|"
    r"enzymes?|proteins?|chromosomes?|variants?)\b",
    re.IGNORECASE,
)
EVERYDAY = re.compile(
    r"\b(?:feel\w*|notice\w*|drink\w*|eat\w*|face|skin|eyes?|taste\w*|"
    r"morning\w*|evening\w*|coffee|milk|friends?|family|daily|everyday|"
    r"moments?|glass\w*|meals?|sun\w*)\b",
    re.IGNORECASE,
)
WORD = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")
LAYERS = ("simple", "genetic", "technical", "practical_takeaway", "research_spotlight")


def measure(
    entry: TraitEntry,
    record: RunRecord | None,
    sources_text: str,
    benchmark: TraitEntry | None,
) -> dict[str, float | str]:
    """``record`` is None for the hand-written entry (no run, no speed)."""
    found: dict[str, float | str] = {}
    layers = sections_by_layer(entry)
    text = " ".join(body for bodies in layers.values() for body in bodies)
    words = WORD.findall(text)
    count = len(words)
    sections = sum(len(bodies) for bodies in layers.values())
    found["sections"] = sections
    for layer, bodies in layers.items():
        found[f"sections_{layer}"] = len(bodies)
    fewest = {layer: SECTION_COUNTS[layer][0] for layer in LAYERS}
    if record is not None and not record.snippet_ids:
        fewest["research_spotlight"] = 1
    found["floors_met"] = float(
        all(len(layers[layer]) >= fewest[layer] for layer in LAYERS)
    )
    found["words_sections"] = count
    found["words_per_section"] = round(count / max(1, sections), 1)
    ease, grade = readability(text)
    found["flesch_reading_ease"] = ease
    found["fk_grade"] = grade
    found["jargon_per_100"] = per_100(JARGON, text, count)
    found["everyday_per_100"] = per_100(EVERYDAY, text, count)
    found["copied_share"] = copied_share(text, sources_text)
    if benchmark is not None:
        theirs = sections_by_layer(benchmark)
        their_text = " ".join(body for bodies in theirs.values() for body in bodies)
        their_sections = sum(len(bodies) for bodies in theirs.values())
        found["benchmark_sections"] = round(sections / max(1, their_sections), 2)
        found["benchmark_words"] = round(
            count / max(1, len(WORD.findall(their_text))), 2
        )
    if record is not None:
        found.update(speed(record))
    # Every count as a float, so run.json keeps one number type.
    measured: dict[str, float | str] = {
        name: value if isinstance(value, str) else float(value)
        for name, value in found.items()
    }
    measured["machine"] = platform.processor() or platform.machine()
    return measured


def sections_by_layer(entry: TraitEntry) -> dict[str, list[str]]:
    texts = entry.texts
    groups = {
        "simple": texts.layers.simple,
        "genetic": texts.layers.genetic,
        "technical": texts.layers.technical,
        "practical_takeaway": texts.practical_takeaway,
        "research_spotlight": texts.research_spotlight,
    }
    return {layer: [s.body for s in sections] for layer, sections in groups.items()}


def readability(text: str) -> tuple[float, float]:
    """(Flesch Reading Ease, Flesch-Kincaid grade) of a text; (0, 0) if empty."""
    words = WORD.findall(text)
    sentences = max(1, len(re.findall(r"[.!?]+(?:\s|$)", text)))
    if not words:
        return 0.0, 0.0
    syllables = sum(syllable_count(word) for word in words)
    per_sentence = len(words) / sentences
    per_word = syllables / len(words)
    ease = 206.835 - 1.015 * per_sentence - 84.6 * per_word
    grade = 0.39 * per_sentence + 11.8 * per_word - 15.59
    return round(ease, 1), round(grade, 1)


def syllable_count(word: str) -> int:
    """Vowel groups, less a silent final "e": "enzyme" 2, "the" 1."""
    word = word.lower()
    groups = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith(("le", "ee")) and groups > 1:
        groups -= 1
    return max(1, groups)


def per_100(pattern: re.Pattern[str], text: str, words: int) -> float:
    return round(100 * len(pattern.findall(text)) / max(1, words), 1)


def copied_share(text: str, sources_text: str) -> float:
    """The share of the text's eight-word runs found word for word in the
    sources (case and punctuation ignored)."""
    ours = [word.lower() for word in WORD.findall(text)]
    theirs = [word.lower() for word in WORD.findall(sources_text)]
    runs = {tuple(ours[i : i + COPY_RUN]) for i in range(len(ours) - COPY_RUN + 1)}
    if not runs:
        return 0.0
    source_runs = {
        tuple(theirs[i : i + COPY_RUN]) for i in range(len(theirs) - COPY_RUN + 1)
    }
    return round(len(runs & source_runs) / len(runs), 3)


def speed(record: RunRecord) -> dict[str, float]:
    """The model's time and tokens, from the calls it really answered."""
    if record.llm is None or not record.llm.exchanges:
        return {}
    if record.drafter != "llm":  # the model failed: its numbers are no draft's
        return {"model_failed": 1.0}
    calls = record.llm.exchanges
    fresh = [call for call in calls if not call.cached]
    found: dict[str, float] = {
        "model_calls": len(calls),
        "cached_calls": len(calls) - len(fresh),
    }
    if not fresh:
        return found
    found["model_seconds"] = round(sum(call.elapsed_seconds for call in fresh), 1)
    found["tokens_read"] = sum(call.prompt_tokens or 0 for call in fresh)
    found["tokens_written"] = sum(call.completion_tokens or 0 for call in fresh)
    if fresh[0].tokens_per_second:
        found["tokens_per_second"] = fresh[0].tokens_per_second
    for name in ("load_seconds", "prompt_seconds", "write_seconds"):
        spent = [getattr(call, name) for call in fresh if getattr(call, name)]
        if spent:
            found[name] = round(sum(spent), 1)
    return found


def gpu_share(base_url: str, model: str) -> float | None:
    """For Ollama: the share of the loaded model that sits on the GPU (from
    ``/api/ps``, while the model is still loaded), else None."""
    root = re.sub(r"/v1$", "", base_url.rstrip("/"))
    try:
        with urlopen(f"{root}/api/ps", timeout=5) as response:
            loaded = json.loads(response.read()).get("models", [])
    except (OSError, ValueError):
        return None
    for item in loaded:
        if item.get("name") == model or item.get("model") == model:
            size = item.get("size") or 0
            return round((item.get("size_vram") or 0) / size, 2) if size else None
    return None
