"""Loading the two catalog folders: only approved, unedited entries are served."""

import json
import shutil
from pathlib import Path

from backend.models.api import CatalogName
from backend.models.trait import TraitEntry, approve
from backend.services.catalog import (
    CATALOG_ROOT,
    load_catalog,
    load_catalogs,
    rsid_detail,
    rsid_items,
    search,
    trait_detail,
    trait_summary,
)

MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"


def copy_manual(root: Path, name: str = "manual") -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy(MANUAL, folder / MANUAL.name))


def test_repository_manual_catalog_serves_alcohol_flush() -> None:
    catalogs = load_catalogs()
    assert "alcohol_flush" in catalogs["manual"].traits
    assert catalogs["manual"].skipped == {}
    assert catalogs["pipeline"].traits == {} or catalogs["pipeline"].skipped == {}


def test_drafts_and_edited_files_are_skipped_with_a_reason(tmp_path: Path) -> None:
    path = copy_manual(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["texts"]["description"] = "Edited after approval."
    (tmp_path / "manual" / "alcohol_flush.json").write_text(
        json.dumps(data), encoding="utf-8"
    )
    draft = json.loads(path.read_text(encoding="utf-8"))
    draft["id"] = "other_trait"
    draft["review"] = {"status": "draft"}
    (tmp_path / "manual" / "other_trait.json").write_text(
        json.dumps(draft), encoding="utf-8"
    )
    (tmp_path / "manual" / "broken.json").write_text("{not json", encoding="utf-8")
    renamed = json.loads(path.read_text(encoding="utf-8"))
    (tmp_path / "manual" / "renamed.json").write_text(
        json.dumps(renamed), encoding="utf-8"
    )
    catalog = load_catalog("manual", tmp_path)
    assert catalog.traits == {}
    assert set(catalog.skipped) == {
        "alcohol_flush.json",
        "other_trait.json",
        "broken.json",
        "renamed.json",
    }
    assert "edited since approval" in catalog.skipped["alcohol_flush.json"]
    assert "not approved" in catalog.skipped["other_trait.json"]
    assert catalog.skipped["broken.json"].startswith("invalid entry")
    assert catalog.skipped["renamed.json"] == "file name must be alcohol_flush.json"


def test_tampering_with_the_stored_hash_does_not_help(tmp_path: Path) -> None:
    path = copy_manual(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["review"]["approved_sha256"] = "0" * 64
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_catalog("manual", tmp_path).traits == {}


def test_an_entry_in_the_other_method_folder_is_skipped(tmp_path: Path) -> None:
    """An approved manual entry copied into pipeline/ (or the reverse) is not
    served as that catalog's own entry, however valid its hash."""
    copy_manual(tmp_path, "pipeline")
    manual = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    provenance = manual.provenance.model_copy(update={"method": "pipeline"})
    pipeline_entry = approve(manual.model_copy(update={"provenance": provenance}), "t")
    (tmp_path / "manual").mkdir()
    (tmp_path / "manual" / "alcohol_flush.json").write_text(
        json.dumps(pipeline_entry.model_dump(mode="json")), encoding="utf-8"
    )
    catalogs = load_catalogs(tmp_path)
    pairs: tuple[tuple[CatalogName, CatalogName], ...] = (
        ("pipeline", "manual"),
        ("manual", "pipeline"),
    )
    for name, method in pairs:
        assert catalogs[name].traits == {}
        assert catalogs[name].skipped == {
            "alcohol_flush.json": f"provenance method {method} in {name} catalog"
        }


def test_reapproval_after_an_edit_loads_again(tmp_path: Path) -> None:
    path = copy_manual(tmp_path, "pipeline")
    entry = TraitEntry.model_validate(json.loads(path.read_text(encoding="utf-8")))
    provenance = entry.provenance.model_copy(update={"method": "pipeline"})
    edited = entry.model_copy(
        update={"name": "Alcohol Flush (edited)", "provenance": provenance}
    )
    path.write_text(
        json.dumps(approve(edited, "tester").model_dump(mode="json")), encoding="utf-8"
    )
    catalogs = load_catalogs(tmp_path)
    assert catalogs["pipeline"].traits["alcohol_flush"].name == "Alcohol Flush (edited)"
    assert catalogs["manual"].traits == {}, "an absent folder is an empty catalog"


def test_projections_follow_the_original_page_contract() -> None:
    catalog = load_catalog("manual")
    entry = catalog.traits["alcohol_flush"]
    summary = trait_summary(entry)
    assert summary.strategy == "decision_table" and summary.marker_count == 1
    assert {"rs671", "ALDH2"} <= set(summary.search_terms)
    assert not {"Likely", "Less likely", "Unavailable"} & set(summary.search_terms)
    detail = trait_detail(entry)
    assert [marker.rsid for marker in detail.markers] == ["rs671"]
    assert detail.markers[0].role == "primary"
    assert [m.genotype for m in detail.markers[0].genotype_meanings] == [
        "GG",
        "AG",
        "AA",
    ]
    assert set(detail.outcomes) == {
        "no_copies",
        "one_copy",
        "two_copies",
        "unavailable",
    }
    assert detail.genetic_explanation and detail.limitations
    assert detail.sources[0].reference == "rs671"


def test_rsid_catalog_is_derived_from_approved_entries(tmp_path: Path) -> None:
    path = copy_manual(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    # A second trait using the same marker as context, sharing one source.
    data["id"] = "second_trait"
    data["name"] = "Second Trait"
    data["category"] = "nutrition"
    data["evidence_level"] = "limited"
    data["markers"][0]["summary"] = "Second description of rs671."
    data["markers"][0]["genotype_meanings"][0]["meaning"] = "Different meaning."
    data["interpretation"] = {
        "strategy": "educational",
        "outcomes": {
            "educational": {
                "tone": "uncertain",
                "label": "Educational",
                "headline": "h",
                "headline_tooltip": "t",
                "card_tooltip": "c",
                "outcome_summary": "s",
            }
        },
    }
    for meaning in data["markers"][0]["genotype_meanings"]:
        meaning.pop("outcome", None)
    second = approve(
        TraitEntry.model_validate({**data, "review": {"status": "draft"}}), "t"
    )
    (tmp_path / "manual" / "second_trait.json").write_text(
        json.dumps(second.model_dump(mode="json")), encoding="utf-8"
    )
    catalog = load_catalog("manual", tmp_path)
    items = rsid_items(catalog)
    assert [item.rsid for item in items] == ["rs671"]
    assert items[0].trait_count == 2 and items[0].evidence_level == "strong"
    assert items[0].gene == "ALDH2"
    detail = rsid_detail(catalog, "RS671")
    assert detail is not None and detail.rsid == "rs671"
    assert [link.trait_id for link in detail.traits] == [
        "alcohol_flush",
        "second_trait",
    ]
    assert [link.role for link in detail.traits] == ["primary", "context"]
    assert len(detail.genotype_meanings) == 4, "distinct meanings are grouped per trait"
    assert len({source.url for source in detail.sources}) == len(detail.sources)
    assert rsid_detail(catalog, "rs999") is None


def test_search_finds_traits_by_keyword_gene_and_rsid() -> None:
    catalog = load_catalog("manual")
    for query in ("flush", "ALDH2", "rs671", "acetaldehyde"):
        kinds = {r.kind for r in search(catalog, query).results}
        assert "trait" in kinds, query
    assert {r.kind for r in search(catalog, "rs671").results} == {"trait", "rsid"}
    assert search(catalog, "lactose").results == []
    assert search(catalog, "flush", category="nutrition").results == []
    assert search(catalog, "flush", evidence_level="limited").results == []
    assert len(search(catalog, "rs671", limit=1).results) == 1
