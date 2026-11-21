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
from backend.services.research.types import RunInputs, RunRecord

from .research import fakes

MANUAL = CATALOG_ROOT / "manual" / "alcohol_flush.json"


def add_run(
    root: Path,
    run_id: str,
    model: str | None,
    hour: int,
    words: float,
    *,
    source: str = "alcohol_flush-research",
    prompt: str = "p1",
    background: bool = True,
    effect_pmid: str = "2562960",
    terms: tuple[str, ...] = (),
    cached: bool = False,
) -> None:
    """A measured run with a draft. By default every run read the same
    research run, prompt, effect and background, as a fair comparison does."""
    folder = root / "curation" / "runs" / run_id
    folder.mkdir(parents=True)
    record = RunRecord.model_validate(
        {
            "run_id": run_id,
            "source_run": source,
            "background": (
                {"genes": {"ALDH2": "An enzyme."}, "everyday": "Red cheeks."}
                if background and model
                else None
            ),
            "trait_id": "alcohol_flush",
            "trait_name": "Alcohol Flush Reaction",
            "started_at": datetime(2026, 11, 19, hour, tzinfo=timezone.utc),
            "drafter": "llm" if model else "template",
            "llm": (
                {
                    "base_url": "http://x",
                    "model": model,
                    "prompt_version": prompt,
                    "exchanges": [{"call": 1, "elapsed_seconds": 9, "cached": cached}],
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
    seed = fakes.seed()
    assert seed.effect is not None
    effect = seed.effect.model_copy(update={"pmid": effect_pmid})
    inputs = RunInputs(
        seed=seed.model_copy(update={"effect": effect, "phenotype_terms": list(terms)}),
        limit=20,
    )
    (folder / "inputs.json").write_text(inputs.model_dump_json(), encoding="utf-8")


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


def test_versions_that_read_different_inputs_are_named_in_problems(
    tmp_path: Path,
) -> None:
    """A fair comparison redrafts one research run with every model; the
    table says when its versions read something else."""
    add_run(tmp_path, "alcohol_flush-a", "model-s", 9, 100)
    add_run(tmp_path, "alcohol_flush-b", "model-b", 10, 100)
    add_run(tmp_path, "alcohol_flush-t", None, 11, 100, prompt="")  # template
    _, problems = comparison_rows(tmp_path)
    assert problems == [], "same research, effect, prompt; the template has none"

    add_run(tmp_path, "alcohol_flush-c", "model-c", 12, 100, source="other-research")
    add_run(tmp_path, "alcohol_flush-d", "model-d", 12, 100, prompt="p2")
    add_run(tmp_path, "alcohol_flush-e", "model-e", 12, 100, effect_pmid="1")
    add_run(tmp_path, "alcohol_flush-f", "model-f", 12, 100, background=False)
    _, problems = comparison_rows(tmp_path)
    text = " | ".join(problems)
    assert "differ in research run" in text and "model-c: other-research" in text
    assert "differ in prompt version" in text and "model-d: p2" in text
    assert "differ in declared effect" in text
    assert "model-f (alcohol_flush-f) was drafted without the gene" in text
    assert len(problems) == 4, problems


def test_a_fully_cached_redraft_falls_back_to_an_older_run_and_is_flagged(
    tmp_path: Path,
) -> None:
    """A redraft answered wholly from the reply cache measured nothing and is
    left out; the model's older run, from another research run, stands in."""
    add_run(tmp_path, "alcohol_flush-1", "model-s", 8, 100, source="first")
    add_run(tmp_path, "alcohol_flush-2", "model-b", 9, 100, source="second")
    add_run(
        tmp_path, "alcohol_flush-3", "model-s", 10, 100, source="second", cached=True
    )
    rows, problems = comparison_rows(tmp_path)
    small = next(row for row in rows if row.model == "model-s")
    assert small.run_id == "alcohol_flush-1"
    assert any("differ in research run" in p for p in problems), problems


def test_a_redraft_with_other_phenotype_terms_or_no_inputs_is_named(
    tmp_path: Path,
) -> None:
    """A redraft takes the curator's phenotype terms from the current seeds
    file; they change the findings the model reads. A template run counts
    too, and a run without inputs.json cannot be compared."""
    add_run(tmp_path, "alcohol_flush-a", "model-s", 9, 100)
    add_run(tmp_path, "alcohol_flush-b", "model-b", 10, 100, terms=("red face",))
    add_run(tmp_path, "alcohol_flush-t", None, 11, 100, source="elsewhere")
    add_run(tmp_path, "alcohol_flush-n", "model-n", 12, 100)
    (tmp_path / "curation" / "runs" / "alcohol_flush-n" / "inputs.json").unlink()
    _, problems = comparison_rows(tmp_path)
    assert (
        "alcohol_flush: the versions differ in phenotype terms "
        "(model-b (e.g. alcohol_flush-b) vs model-s, template (e.g. alcohol_flush-a))"
    ) in problems
    assert any("template: elsewhere" in p for p in problems), "a template run too"
    assert any(
        "model-n (alcohol_flush-n) has no readable inputs.json" in p for p in problems
    )
    assert not any("declared effect" in p for p in problems)


def test_a_model_whose_only_run_was_cached_is_named(tmp_path: Path) -> None:
    add_run(tmp_path, "alcohol_flush-a", "model-s", 9, 100)
    add_run(tmp_path, "alcohol_flush-c", "model-c", 10, 100, cached=True)
    rows, problems = comparison_rows(tmp_path)
    assert {row.model for row in rows} == {"model-s"}
    assert any(
        p.startswith("alcohol_flush: model-c has no measured version") for p in problems
    ), problems


def test_a_trait_whose_every_run_was_cached_is_named(tmp_path: Path) -> None:
    add_run(tmp_path, "alcohol_flush-c", "model-c", 10, 100, cached=True)
    rows, problems = comparison_rows(tmp_path)
    assert rows == []
    assert any("model-c has no measured version" in p for p in problems), problems


def test_a_missing_seed_field_is_the_same_as_an_empty_one(tmp_path: Path) -> None:
    """Runs saved before a seed field existed have no key for it."""
    add_run(tmp_path, "alcohol_flush-a", "model-s", 9, 100)
    add_run(tmp_path, "alcohol_flush-b", "model-b", 10, 100)
    inputs = tmp_path / "curation" / "runs" / "alcohol_flush-a" / "inputs.json"
    data = json.loads(inputs.read_text(encoding="utf-8"))
    del data["seed"]["phenotype_terms"]
    inputs.write_text(json.dumps(data), encoding="utf-8")
    _, problems = comparison_rows(tmp_path)
    assert problems == [], problems


def test_a_run_with_part_of_the_background_failed_is_named(tmp_path: Path) -> None:
    """NCBI answered but Wikipedia did not: the model read a thinner input."""
    add_run(tmp_path, "alcohol_flush-a", "model-s", 9, 100)
    add_run(tmp_path, "alcohol_flush-b", "model-b", 10, 100)
    path = tmp_path / "curation" / "runs" / "alcohol_flush-b" / "run.json"
    record = RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
    failed = record.model_copy(
        update={
            "warnings": ["Wikipedia text for 'Alcohol Flush Reaction' failed: HTTP 503"]
        }
    )
    path.write_text(failed.model_dump_json(), encoding="utf-8")
    _, problems = comparison_rows(tmp_path)
    assert problems == [
        "alcohol_flush: model-b (alcohol_flush-b) was drafted with part of the "
        "background only: Wikipedia text for 'Alcohol Flush Reaction' failed: HTTP 503"
    ]


def test_a_background_failure_is_quoted_with_its_cause_not_its_url(
    tmp_path: Path,
) -> None:
    add_run(tmp_path, "alcohol_flush-a", "model-s", 9, 100)
    path = tmp_path / "curation" / "runs" / "alcohol_flush-a" / "run.json"
    record = RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
    warning = (
        "NCBI Gene summary of ALDH2 failed: https://eutils.ncbi.nlm.nih.gov/"
        "entrez/eutils/esearch.fcgi?db=gene&retmode=json&term=ALDH2: not "
        "fetched by the original run"
    )
    path.write_text(
        record.model_copy(update={"warnings": [warning]}).model_dump_json(),
        encoding="utf-8",
    )
    _, problems = comparison_rows(tmp_path)
    assert problems == [
        "alcohol_flush: model-s (alcohol_flush-a) was drafted with part of the "
        "background only: NCBI Gene summary of ALDH2 failed: not fetched by the "
        "original run"
    ]
