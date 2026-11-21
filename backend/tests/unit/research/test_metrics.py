import json
from datetime import datetime, timezone

from backend.models.trait import TraitEntry
from backend.services.catalog import CATALOG_ROOT
from backend.services.research.metrics import (
    copied_share,
    measure,
    readability,
    syllable_count,
)
from backend.services.research.types import RunRecord

MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"


def manual() -> TraitEntry:
    return TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))


def record(**fields: object) -> RunRecord:
    return RunRecord.model_validate(
        {
            "run_id": "alcohol_flush-test",
            "trait_id": "alcohol_flush",
            "trait_name": "Alcohol Flush Reaction",
            "started_at": datetime(2026, 11, 19, tzinfo=timezone.utc),
            **fields,
        }
    )


def test_syllables_and_readability() -> None:
    assert [syllable_count(w) for w in ("the", "enzyme", "table", "acetaldehyde")] == [
        1,
        2,
        2,
        5,
    ]
    easy, easy_grade = readability("The cat sat on the mat. It was warm.")
    hard, hard_grade = readability(
        "Acetaldehyde accumulation reflects diminished mitochondrial "
        "aldehyde dehydrogenase activity."
    )
    assert easy > hard and easy_grade < hard_grade
    assert readability("") == (0.0, 0.0)


def test_copied_share_counts_eight_word_runs() -> None:
    source = "the inactive allele is dominant so one copy was enough to change it"
    copied = "We read that the inactive allele is dominant so one copy was enough."
    assert copied_share(copied, source) == 0.5  # 3 of the 6 runs are copied
    assert copied_share("Faces turn red after a drink for some people.", source) == 0


def test_the_hand_written_entry_against_itself() -> None:
    entry = manual()
    found = measure(entry, None, "", entry)
    assert found["sections"] == 17 and found["floors_met"] == 1.0
    assert found["sections_genetic"] == 4
    assert found["benchmark_sections"] == 1.0 and found["benchmark_words"] == 1.0
    assert 0 < float(found["flesch_reading_ease"]) < 100
    assert "model_seconds" not in found, "no model, no speed"


def test_speed_comes_from_the_calls_the_model_really_answered() -> None:
    llm = {
        "base_url": "http://127.0.0.1:11434",
        "model": "qwen2.5:7b",
        "exchanges": [
            {
                "call": 1,
                "elapsed_seconds": 100,
                "prompt_tokens": 4000,
                "completion_tokens": 3000,
                "tokens_per_second": 40,
                "load_seconds": 10,
                "write_seconds": 75,
            },
            {"call": 2, "elapsed_seconds": 20, "completion_tokens": 400},
            {
                "call": 3,
                "elapsed_seconds": 0.1,
                "completion_tokens": 99,
                "cached": True,
            },
        ],
    }
    found = measure(manual(), record(llm=llm, drafter="llm"), "", None)
    assert found["model_calls"] == 3 and found["cached_calls"] == 1
    assert found["model_seconds"] == 120, "the cached reply took no model time"
    assert found["tokens_read"] == 4000 and found["tokens_written"] == 3400
    assert found["tokens_per_second"] == 40 and found["load_seconds"] == 10
    assert "benchmark_sections" not in found


def test_a_failed_model_and_a_cached_draft_get_no_speed() -> None:
    llm = {
        "base_url": "http://x",
        "model": "m",
        "exchanges": [{"call": 1, "elapsed_seconds": 3, "cached": True}],
    }
    failed = measure(manual(), record(llm=llm, drafter="template"), "", None)
    assert failed["model_failed"] == 1 and "model_seconds" not in failed
    cached = measure(manual(), record(llm=llm, drafter="llm"), "", None)
    assert cached["cached_calls"] == 1 and "model_seconds" not in cached


def test_without_research_sentences_one_research_section_meets_the_floor() -> None:
    entry = manual()
    texts = entry.texts.model_copy(
        update={"research_spotlight": entry.texts.research_spotlight[:1]}
    )
    short = entry.model_copy(update={"texts": texts})
    assert measure(short, record(), "", None)["floors_met"] == 1.0  # no snippets
    with_snippets = record(snippet_ids=["f9"])
    assert measure(short, with_snippets, "", None)["floors_met"] == 0.0
