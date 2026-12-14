"""Separate working drafts by method while reading existing flat draft files."""

import json
from pathlib import Path
from typing import Literal

Method = Literal["manual", "pipeline"]
METHODS: tuple[Method, ...] = ("manual", "pipeline")


def draft_method(path: Path) -> Method | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        method = data.get("provenance", {}).get("method")
    except (OSError, ValueError, AttributeError):
        return None
    return method if method in ("manual", "pipeline") else None


def draft_path(root: Path, trait_id: str, method: Method) -> Path:
    """Prefer a method's folder; keep an existing legacy draft in place."""
    target = root / method / f"{trait_id}.json"
    legacy = root / f"{trait_id}.json"
    if not target.exists() and legacy.is_file() and draft_method(legacy) == method:
        return legacy
    return target


def draft_files(root: Path) -> list[tuple[Path, Method | None]]:
    files: dict[tuple[str, Method | None], tuple[Path, Method | None]] = {}
    for path in sorted(root.glob("*.json")):
        method = draft_method(path)
        files[(path.stem, method)] = (path, method)
    for method in METHODS:
        for path in sorted((root / method).glob("*.json")):
            files[(path.stem, method)] = (path, method)
    return list(files.values())
