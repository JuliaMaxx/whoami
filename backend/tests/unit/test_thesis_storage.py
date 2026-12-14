from pathlib import Path

from backend.services.thesis_storage import run_record_files, thesis_path


def test_new_artifacts_use_thesis_and_existing_legacy_files_still_load(
    tmp_path: Path,
) -> None:
    assert thesis_path(tmp_path, "effort.csv") == tmp_path / "thesis/effort.csv"
    legacy = tmp_path / "curation/effort.csv"
    legacy.parent.mkdir()
    legacy.write_text("legacy", encoding="utf-8")
    assert thesis_path(tmp_path, "effort.csv") == legacy
    current = tmp_path / "thesis/effort.csv"
    current.parent.mkdir()
    current.write_text("current", encoding="utf-8")
    assert thesis_path(tmp_path, "effort.csv") == current


def test_preserved_runs_take_precedence_without_duplicating_local_history(
    tmp_path: Path,
) -> None:
    for folder in ("curation", "thesis"):
        path = tmp_path / folder / "runs/shared/run.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}", encoding="utf-8")
    assert run_record_files(tmp_path) == [tmp_path / "thesis/runs/shared/run.json"]
