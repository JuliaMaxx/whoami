"""Export a separate original-layout workspace without modifying evidence."""

import argparse
import os
import shutil
from pathlib import Path


def export(destination: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    destination = destination.resolve()
    if destination == root or root in destination.parents:
        raise ValueError("Choose a destination outside the repository")
    # Historical nested response paths can exceed Windows' legacy MAX_PATH.
    if os.name == "nt":
        root = Path("\\\\?\\" + str(root))
        destination = Path("\\\\?\\" + str(destination))
    destination.mkdir(parents=True, exist_ok=False)
    ignore = shutil.ignore_patterns(
        "__pycache__", "*.pyc", "node_modules", "dist", "cache"
    )
    for name in ("backend", "data", "curation"):
        shutil.copytree(root / name, destination / name, ignore=ignore)
    for name in ("requirements.txt", "pyproject.toml", "mypy.ini"):
        shutil.copy2(root / name, destination / name)
    for name in ("runs", "cache"):
        source = root / "thesis" / name
        if source.is_dir():
            shutil.copytree(source, destination / "curation" / name, dirs_exist_ok=True)
    for name in (
        "experiments",
        "first-pass",
        "EXPERIMENT.md",
        "effort.csv",
        "readability.csv",
        "model-ratings.csv",
        "measurements.md",
        "manual_pipeline_draft_differences.md",
        "manual_trait_review_changes.md",
        "pipeline_trait_review_changes.md",
    ):
        source = root / "thesis" / name
        target = destination / "curation" / name
        if source.is_dir():
            shutil.copytree(source, target, ignore=ignore)
        else:
            shutil.copy2(source, target)
    print(f"Exported historical layout to {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    export(parser.parse_args().destination)
