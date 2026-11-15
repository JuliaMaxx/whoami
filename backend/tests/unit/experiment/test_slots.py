"""Slot paths are stable and cover every text of the manual alcohol-flush entry."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from backend.models.trait import TraitEntry
from backend.services.experiment.slots import facts, section_keys, slots

ROOT = Path(__file__).resolve().parents[4]
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"
# Fields whose values are facts or bookkeeping, not prose a reader sees.
FACT_FIELDS = {
    "schema_version",
    "id",
    "category",
    "evidence_level",
    "finding_ids",
    "rsid",
    "gene",
    "alleles",
    "genome_build",
    "chromosome",
    "position",
    "genotype",
    "outcome",
    "strategy",
    "primary_marker",
    "tone",
    "url",
    "doi",
    "pmid",
    "source_id",
    "support",
    "allele",
}


def load() -> TraitEntry:
    return TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))


@pytest.fixture
def entry() -> TraitEntry:
    return load()


def test_known_paths_of_the_manual_entry(entry: TraitEntry) -> None:
    found = slots(entry)
    assert found["name"] == "Alcohol Flush Reaction"
    assert found["texts.description"] == entry.texts.description
    simple = "texts.layers.simple[What the trait actually describes]"
    assert found[f"{simple}.title"] == "What the trait actually describes"
    assert found["texts.layers.genetic[Trait result].title"] == "Trait result"
    technical = "texts.layers.technical[Why the interpretation still has limits]"
    assert found[f"{technical}.body"] == entry.texts.layers.technical[2].body
    takeaway = "texts.practical_takeaway[Do not confuse lower flushing with lower risk]"
    assert found[f"{takeaway}.body"] == entry.texts.practical_takeaway[1].body
    spotlight = "texts.research_spotlight[A model example in genetics education]"
    assert found[f"{spotlight}.body"].startswith(
        "Alcohol flushing is often used in teaching"
    )
    assert "texts.layers.simple[0].title" not in found  # never keyed by position
    assert found["markers[rs671].summary"] == entry.markers[0].summary
    assert found["markers[rs671].meanings[GG].effect"] == "Lower flushing likelihood"
    assert found["markers[rs671].meanings[AG].meaning"].startswith("One copy")
    assert (
        found["outcomes[one_copy].headline"]
        == "You are likely to flush after drinking alcohol."
    )
    assert found["outcomes[unavailable].label"] == "Unavailable"
    assert found["outcomes[no_copies].card_tooltip"].startswith("For alcohol flush")
    assert found["limitations[5]"] == entry.limitations[5]
    assert found["keywords"] == (
        "alcohol flush; acetaldehyde; ALDH2; facial flushing; East Asian flush; rs671"
    )
    assert found["evidence_rationale"] == entry.evidence_rationale
    assert found["findings[f4].locator"] == "Table 1, Main model, rs671 row"
    assert found["findings[f3].phenotype"] == "self-reported alcohol flushing"
    assert found["findings[f2].population"] == (
        "24 liver samples from Japanese individuals"
    )
    assert found["sources[cho_2023].name"] == "Cho et al. 2023"
    assert found["sources[crabb_1989].reference"].startswith("Journal of Clinical")
    assert "findings[f1].quote" not in found  # an absent optional text has no slot


def test_every_text_of_the_manual_entry_has_a_slot(entry: TraitEntry) -> None:
    found = slots(entry)
    values = set(found.values()) | set(found["keywords"].split("; "))
    data = entry.model_dump(mode="json", exclude={"review", "provenance"})
    leaves = list(_text_leaves(data))
    assert len(leaves) > 60
    assert [leaf for leaf in leaves if leaf not in values] == []


def _text_leaves(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key not in FACT_FIELDS:
                yield from _text_leaves(value)
    elif isinstance(node, list):
        for item in node:
            yield from _text_leaves(item)
    elif isinstance(node, str):
        yield node


def test_facts_name_the_checkable_values(entry: TraitEntry) -> None:
    found = facts(entry)
    assert found["id"] == "alcohol_flush" and found["evidence_level"] == "strong"
    assert found["markers[rs671].gene"] == "ALDH2"
    assert found["markers[rs671].alleles"] == "A/G"
    assert found["markers[rs671].placements[GRCh37]"] == "chr12:112241766"
    assert found["markers[rs671].placements[GRCh38]"] == "chr12:111803962"
    assert found["markers[rs671].meanings[AG].outcome"] == "one_copy"
    assert found["markers[rs671].finding_ids"] == "f1, f2, f3, f4"
    assert found["interpretation.strategy"] == "decision_table"
    assert found["interpretation.primary_marker"] == "rs671"
    assert found["rules[AA]"] == "two_copies"
    assert found["outcomes[unavailable].tone"] == "uncertain"
    assert found["outcomes[one_copy].finding_ids"] == "f2, f3, f4"
    assert found["outcomes[unavailable].finding_ids"] == ""
    simple = "texts.layers.simple[What the trait actually describes]"
    assert found[f"{simple}.finding_ids"] == "f2, f3"
    assert found["findings[f3].allele"] == "A"
    assert found["findings[f3].support"] == "supports"
    assert found["findings[f3].source_id"] == "cho_2023"
    assert found["sources[cho_2023].pmid"] == "37875790"
    assert found["sources[cho_2023].doi"] == "10.1186/s12864-023-09721-7"
    assert "sources[dbsnp_rs671].pmid" not in found
    assert not set(found) & set(slots(entry)), "a path is a text or a fact, never both"


def test_paths_are_stable_and_ignore_meaningless_order(entry: TraitEntry) -> None:
    again = load()
    assert list(slots(entry)) == list(slots(again)) and slots(entry) == slots(again)
    assert facts(entry) == facts(again)
    data = entry.model_dump(mode="json")
    data["markers"][0]["alleles"] = ["G", "A"]
    data["interpretation"]["outcomes"]["one_copy"]["finding_ids"] = ["f4", "f3", "f2"]
    reordered = TraitEntry.model_validate(data)
    assert facts(reordered) == facts(entry)


def test_an_inserted_paragraph_does_not_rename_the_others(entry: TraitEntry) -> None:
    data = entry.model_dump(mode="json")
    new = {"title": "Inserted first", "body": "Fictional new paragraph."}
    data["texts"]["layers"]["simple"].insert(0, new)
    inserted = TraitEntry.model_validate(data)
    before, after = slots(entry), slots(inserted)
    assert set(after) - set(before) == {
        "texts.layers.simple[Inserted first].title",
        "texts.layers.simple[Inserted first].body",
    }
    assert {path: after[path] for path in before} == before
    assert set(facts(inserted)) - set(facts(entry)) == {
        "texts.layers.simple[Inserted first].finding_ids"
    }


def test_a_title_used_twice_in_a_block_is_numbered(entry: TraitEntry) -> None:
    data = entry.model_dump(mode="json")
    data["texts"]["practical_takeaway"][2]["title"] = "Treat symptoms as real data"
    keys = section_keys(TraitEntry.model_validate(data))
    assert keys["practical_takeaway[0]"] == (
        "practical_takeaway[Treat symptoms as real data]"
    )
    assert keys["practical_takeaway[2]"] == (
        "practical_takeaway[Treat symptoms as real data (2)]"
    )
    # The same title in another block is a different paragraph.
    assert keys["layers.genetic[3]"] == "layers.genetic[Trait result]"
