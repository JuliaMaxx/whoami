"""The citations block (a field linked to a source or a place in a source),
linked-field coverage, and manual drafts written field by field."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.models.draft import (
    PLACEHOLDER,
    DraftEntry,
    DraftMarker,
    DraftOutcome,
    DraftPlacement,
    DraftRule,
    PreviewUnavailable,
    empty_draft,
    missing,
    previewable,
    to_entry,
)
from backend.models.trait import (
    TraitEntry,
    content_sha256,
    field_paths,
    is_approved,
    linked_paths,
)
from backend.services.research.checks import check_entry

ROOT = Path(__file__).resolve().parents[3]
MANUAL = ROOT / "data/catalog/manual/alcohol_flush.json"


def manual_data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(MANUAL.read_text(encoding="utf-8"))
    return data


def test_paths_name_fields_by_rsid_genotype_result_and_position() -> None:
    entry = TraitEntry.model_validate(manual_data())
    paths = field_paths(entry)
    for path in (
        "name",
        "keywords",
        "evidence_level",
        "texts.description",
        "texts.layers.simple[0].body",
        "markers.rs671.alleles",
        "markers.rs671.placements.GRCh38",
        "markers.rs671.genotypes.AG.meaning",
        "outcomes.one_copy.headline",
        "rules.AG",
        "limitations[0]",
    ):
        assert path in paths, path
    assert len(paths) == len(set(paths)), "every path once"


def test_links_resolve_and_old_files_keep_their_approval() -> None:
    data = manual_data()
    entry = TraitEntry.model_validate(data)
    assert is_approved(entry), "no citations block: the stored hash still holds"
    data["citations"] = {
        "name": ["crabb_1989"],  # a whole source
        "markers.rs671.alleles": ["f4"],  # a place in a source
    }
    linked = TraitEntry.model_validate(data)
    assert linked.citations["name"] == ["crabb_1989"]
    assert content_sha256(linked) != content_sha256(entry), "links are content"


@pytest.mark.parametrize(
    ("citations", "problem"),
    [
        ({"texts.layers.simple[9].body": ["f1"]}, "is not a field of this entry"),
        ({"markers.rs999.gene": ["f1"]}, "is not a field of this entry"),
        ({"name": ["nope"]}, "links unknown ids"),
    ],
)
def test_a_stale_path_or_unknown_id_is_an_error(
    citations: dict[str, list[str]], problem: str
) -> None:
    data = manual_data()
    data["citations"] = citations
    with pytest.raises(ValidationError, match=problem):
        TraitEntry.model_validate(data)


def test_a_source_and_a_finding_may_not_share_an_id() -> None:
    data = manual_data()
    data["evidence"]["findings"][0]["id"] = "crabb_1989"
    for section in data["texts"]["layers"]["simple"]:
        section["finding_ids"] = [
            "crabb_1989" if i == "f1" else i for i in section["finding_ids"]
        ]
    with pytest.raises(ValidationError, match="used by a source and a finding"):
        TraitEntry.model_validate(data)


def test_coverage_counts_group_findings_and_links() -> None:
    entry = TraitEntry.model_validate(manual_data())
    linked, unlinked = linked_paths(entry)
    assert "markers.rs671.alleles" in linked, "the marker cites findings"
    assert "name" in unlinked and "limitations[0]" in unlinked
    data = manual_data()
    data["citations"] = {"name": ["crabb_1989"]}
    more, _ = linked_paths(TraitEntry.model_validate(data))
    assert len(more) == len(linked) + 1


def test_a_manual_entry_warns_on_unlinked_fields_and_never_errors_on_them() -> None:
    data = manual_data()
    for section in data["texts"]["practical_takeaway"]:
        section["finding_ids"] = []
    entry = TraitEntry.model_validate(data)
    results = check_entry(entry, {})
    names = {(result.name, result.level) for result in results}
    assert ("unlinked_field", "warning") in names
    assert "uncited_section" not in {name for name, _ in names}
    pipeline = entry.model_copy(
        update={
            "provenance": entry.provenance.model_copy(update={"method": "pipeline"})
        }
    )
    assert ("uncited_section", "error") in {
        (r.name, r.level) for r in check_entry(pipeline, {})
    }, "pipeline drafts keep today's rule"


def test_an_empty_manual_draft_lists_what_is_missing_readably() -> None:
    draft = empty_draft("earwax_type", "Earwax Type", "appearance")
    items = {item.path: item.message for item in missing(draft)}
    assert items["texts.layers.simple"] == "Simple layer needs at least one section"
    assert items["texts.description"] == "Description: not written yet"
    assert items["evidence_level"] == "Evidence level: not chosen yet"
    assert "outcomes.unavailable.headline" in items, "the required result is there"
    assert all(not message.startswith("Value error") for message in items.values())


def test_a_marker_whose_genotype_rows_do_not_match_its_alleles_is_named() -> None:
    data = manual_data()
    data["markers"][0]["genotype_meanings"] = data["markers"][0]["genotype_meanings"][
        :2
    ]
    data["provenance"]["method"] = "manual"
    draft = DraftEntry.model_validate(data)
    [item] = missing(draft)
    assert item.path == "markers.rs671"
    assert "genotype meanings must cover exactly ['AA', 'AG', 'GG']" in item.message


def test_a_complete_manual_entry_round_trips_through_its_draft_form() -> None:
    entry = TraitEntry.model_validate(manual_data())
    draft = DraftEntry.from_entry(entry)
    assert missing(draft) == []
    assert previewable(draft) == entry


def test_a_half_written_draft_previews_with_placeholders() -> None:
    draft = empty_draft("earwax_type", "Earwax Type", "appearance")
    with pytest.raises(PreviewUnavailable, match="add a marker"):
        previewable(draft)
    draft.markers.append(
        DraftMarker(
            rsid="rs17822931",
            alleles=["C", "T"],
            placements=[
                DraftPlacement(genome_build="GRCh37", chromosome="16", position=1)
            ],
        )
    )
    with pytest.raises(PreviewUnavailable, match="add at least one rule"):
        previewable(draft)
    draft.interpretation.outcomes["wet"] = DraftOutcome(label="Wet")
    draft.interpretation.outcomes["dry"] = DraftOutcome(label="Dry")
    draft.interpretation.rules = [
        DraftRule(genotype="CC", outcome="wet"),
        DraftRule(genotype="CT", outcome="wet"),
        DraftRule(genotype="TT", outcome="dry"),
    ]
    entry = previewable(draft)
    assert entry.texts.description == PLACEHOLDER
    assert entry.interpretation.outcomes["wet"].label == "Wet"
    assert entry.primary_marker is not None
    assert entry.primary_marker.rsid == "rs17822931"
    assert draft.texts.description == "", "the draft itself is not changed"


def test_bad_links_are_listed_while_the_draft_is_still_half_written() -> None:
    draft = empty_draft("earwax_type", "Earwax Type", "appearance")
    draft.citations = {"markers.rs999.alleles": ["nope"], "name": ["S9"]}
    messages = [item.message for item in missing(draft)]
    assert "markers.rs999.alleles: linked, but the field is gone" in messages
    assert any("S9, which is not a source or a finding" in m for m in messages)
    assert any("not written yet" in m for m in messages), "the rest is listed too"


def test_genotypes_and_rsids_are_read_as_the_strict_model_stores_them() -> None:
    data = manual_data()
    data["provenance"]["method"] = "manual"
    data["markers"][0]["rsid"] = "RS671"
    data["interpretation"]["primary_marker"] = "RS671"
    for row in data["markers"][0]["genotype_meanings"]:
        row["genotype"] = row["genotype"][::-1].lower()  # "AG" -> "ga"
    for rule in data["interpretation"]["rules"]:
        rule["genotype"] = rule["genotype"][::-1]
    data["citations"] = {"rules.AG": ["f4"]}
    draft = DraftEntry.model_validate(data)
    assert {rule.genotype for rule in draft.interpretation.rules} == {
        "AA",
        "AG",
        "GG",
    }
    assert missing(draft) == []


def test_an_rsid_with_spaces_is_the_same_marker_for_links() -> None:
    data = manual_data()
    data["provenance"]["method"] = "manual"
    data["markers"][0]["rsid"] = " rs671 "
    data["interpretation"]["primary_marker"] = "rs671 "
    data["citations"] = {"markers.rs671.gene": ["f4"]}
    draft = DraftEntry.model_validate(data)
    assert draft.markers[0].rsid == "rs671"
    assert missing(draft) == []
    assert to_entry(draft).citations == {"markers.rs671.gene": ["f4"]}


def test_missing_is_never_empty_while_the_strict_model_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = manual_data()
    data["provenance"]["method"] = "manual"
    data["citations"] = {"name": ["S9"]}
    draft = DraftEntry.model_validate(data)
    # Link problems the draft check would miss still keep the draft unfinished.
    monkeypatch.setattr("backend.models.draft.link_problems", lambda _draft: [])
    items = missing(draft)
    assert items, "the strict model's own message is reported"
    assert any("S9" in item.message for item in items)
