import csv
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.models.trait import TraitEntry
from backend.services.catalog import CATALOG_ROOT
from backend.services.experiment.comparison import (
    HAND_WRITTEN,
    comparison_rows,
    models_summary,
    render_comparison,
    write_blind,
    write_csv,
)
from backend.services.research.types import RunRecord

MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"


def add_run(
    root: Path, run_id: str, model: str | None, hour: int, words: float
) -> None:
    folder = root / "curation" / "runs" / run_id
    folder.mkdir(parents=True)
    record = RunRecord.model_validate(
        {
            "run_id": run_id,
            "trait_id": "alcohol_flush",
            "trait_name": "Alcohol Flush Reaction",
            "started_at": datetime(2026, 11, 19, hour, tzinfo=timezone.utc),
            "drafter": "llm" if model else "template",
            "llm": (
                {
                    "base_url": "http://x",
                    "model": model,
                    "exchanges": [{"call": 1, "elapsed_seconds": 9}],
                }
                if model
                else None
            ),
            "tally": {"slots_template": 1},
            "metrics": {"words_sections": words, "flesch_reading_ease": 60.5},
        }
    )
    (folder / "run.json").write_text(record.model_dump_json(), encoding="utf-8")
    entry = TraitEntry.model_validate(json.loads(MANUAL.read_text(encoding="utf-8")))
    (folder / "draft.json").write_text(entry.model_dump_json(), encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    manual = tmp_path / "data" / "catalog" / "manual"
    manual.mkdir(parents=True)
    shutil.copy(MANUAL, manual / "alcohol_flush.json")
    add_run(tmp_path, "alcohol_flush-old", "model-s", 8, 100)  # older: not shown
    add_run(tmp_path, "alcohol_flush-new", "model-s", 9, 300)
    add_run(tmp_path, "alcohol_flush-big", "model-b", 10, 500)
    return tmp_path


def test_the_blind_sheet_hides_which_version_is_which(root: Path) -> None:
    sheet, key_path = write_blind(root, "alcohol_flush")
    key = json.loads(key_path.read_text(encoding="utf-8"))
    versions = key["versions"]
    assert sorted(versions) == ["A", "B", "C"]
    models = sorted(version["model"] for version in versions.values())
    assert models == sorted(["model-b", HAND_WRITTEN, "model-s"])
    small = next(v for v in versions.values() if v["model"] == "model-s")
    assert small["run_id"] == "alcohol_flush-new", "the newest run of a model"
    text = sheet.read_text(encoding="utf-8")
    assert "## Version A" in text and "## Version C" in text
    assert "model-s" not in text and "alcohol_flush-new" not in text
    assert key_path.parent.name == "keys", "the key is not next to the sheet"
    assert "Result with one copy (Likely)" in text
    with pytest.raises(FileExistsError):
        write_blind(root, "alcohol_flush")
    write_blind(root, "alcohol_flush", force=True)
    ratings = root / "curation" / "model-ratings.csv"
    ratings.write_text(
        "trait_id,version,rater,factual_errors,error_notes,interest_1_to_5,"
        "clarity_1_to_5,everyday_1_to_5,publishable,minutes_to_fix,date\n"
        "alcohol_flush,A,me,0,,3,3,3,yes,1,\n",
        encoding="utf-8",
    )
    with pytest.raises(FileExistsError, match="in use"):
        write_blind(root, "alcohol_flush", force=True)  # letters are rated


def test_no_sheet_with_the_hand_written_entry_alone(tmp_path: Path) -> None:
    manual = tmp_path / "data" / "catalog" / "manual"
    manual.mkdir(parents=True)
    shutil.copy(MANUAL, manual / "alcohol_flush.json")
    with pytest.raises(ValueError, match="no measured drafts"):
        write_blind(tmp_path, "alcohol_flush")


def test_the_table_joins_measures_and_ratings_by_version(root: Path) -> None:
    _, key_path = write_blind(root, "alcohol_flush")
    versions = json.loads(key_path.read_text(encoding="utf-8"))["versions"]
    letter = {version["model"]: name for name, version in versions.items()}
    ratings = root / "curation" / "model-ratings.csv"
    with ratings.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "trait_id",
                "version",
                "rater",
                "factual_errors",
                "error_notes",
                "interest_1_to_5",
                "clarity_1_to_5",
                "everyday_1_to_5",
                "publishable",
                "minutes_to_fix",
                "date",
            ]
        )
        writer.writerow(
            ["alcohol_flush", letter["model-b"], "me", 1, "", 4, 4, 3, "yes", 5, ""]
        )
        writer.writerow(
            ["alcohol_flush", letter["model-b"], "you", 3, "", 2, 4, 3, "no", 9, ""]
        )
        writer.writerow(
            ["alcohol_flush", letter[HAND_WRITTEN], "me", 0, "", 5, 5, 5, "yes", 0, ""]
        )
        writer.writerow(["alcohol_flush", "Z", "me", "x", "", 9, 9, 9, "maybe", 0, ""])
        writer.writerow(["alcohol_flush", "Y", "me", 0, "", 3, 3, 3, "no", 1, ""])
    rows, problems = comparison_rows(root)
    by_model = {row.model: row for row in rows}
    assert set(by_model) == {"model-s", "model-b", HAND_WRITTEN}
    big = by_model["model-b"]
    assert big.measures["words_sections"] == 500 and big.measures["slots_template"] == 1
    assert big.raters == 2 and big.ratings["factual_errors"] == 2
    assert big.ratings["publishable"] == 0.5
    assert by_model[HAND_WRITTEN].ratings["interest_1_to_5"] == 5
    assert by_model[HAND_WRITTEN].measures["sections"] == 17, "its own measures"
    assert by_model["model-s"].raters == 0
    assert len(problems) == 2, problems  # the malformed row and letter Y
    add_run(root, "alcohol_flush-newer", "model-b", 11, 900)  # after rating
    rows, _ = comparison_rows(root)
    rated = next(row for row in rows if row.model == "model-b")
    assert rated.run_id == "alcohol_flush-big", "the key's rated run stays"
    summary = {row.model: row for row in models_summary(rows)}
    assert summary["model-b"].trait_id == "1 trait"
    markdown = render_comparison(rows, problems)
    assert "## Per model (mean over traits)" in markdown and "| words |" in markdown
    out = root / "table.csv"
    write_csv(rows, out)
    assert (
        out.read_text(encoding="utf-8")
        .splitlines()[0]
        .startswith("trait_id,version,model,run_id,model_seconds")
    )
