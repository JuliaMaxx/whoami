"""Thesis artifact paths, with compatibility for earlier project layouts."""

from pathlib import Path


def thesis_path(root: Path, *parts: str) -> Path:
    """Use thesis/ for new artifacts; read existing legacy artifacts in place."""
    target = root.joinpath("thesis", *parts)
    legacy = root.joinpath("curation", *parts)
    return legacy if not target.exists() and legacy.exists() else target


def run_record_files(root: Path) -> list[Path]:
    """Merge local runs and preserved thesis inputs, preferring preserved copies."""
    records = {}
    for folder in (root / "curation/runs", root / "thesis/runs"):
        for path in sorted(folder.glob("*/run.json")):
            records[path.parent.name] = path
    return [records[name] for name in sorted(records)]
