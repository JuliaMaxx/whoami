"""The curator's file operations: list, read, save, check and approve entries.

Entries live in three places: ``curation/drafts/`` (pipeline output, never
served), ``data/catalog/pipeline/`` and ``data/catalog/manual/`` (served only
while approved and unedited). Approval writes the content hash into the review
block; the terminal path (``python -m backend.services.curator``) and the HTTP
routes share these functions."""

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from backend.models.api import (
    CatalogName,
    CheckItem,
    EntryDetail,
    EntryLocation,
    EntrySummary,
)
from backend.models.trait import Review, TraitEntry, approve, content_sha256
from backend.services.catalog import CATALOG_ROOT, trait_detail
from backend.services.research import refsnp
from backend.services.research.checks import check_entry
from backend.services.research.run import CACHE_DIR, DRAFTS_DIR
from backend.services.research.types import ResolvedMarker

LOCATIONS: tuple[EntryLocation, ...] = ("drafts", "pipeline", "manual")


class CuratorError(ValueError):
    """A request the curator cannot carry out; the message is shown as is."""


@dataclass(frozen=True)
class CuratorPaths:
    catalog_root: Path = CATALOG_ROOT
    drafts_dir: Path = DRAFTS_DIR
    cache_dir: Path = CACHE_DIR

    @classmethod
    def from_env(cls) -> "CuratorPaths":
        root = os.environ.get("WHOAMI_CATALOG_ROOT")
        drafts = os.environ.get("WHOAMI_DRAFTS_DIR")
        return cls(
            catalog_root=Path(root).resolve() if root else CATALOG_ROOT,
            drafts_dir=Path(drafts).resolve() if drafts else DRAFTS_DIR,
        )

    def folder(self, location: EntryLocation) -> Path:
        if location == "drafts":
            return self.drafts_dir
        return self.catalog_root / location

    def path(self, location: EntryLocation, trait_id: str) -> Path:
        if not trait_id.replace("_", "").isalnum() or trait_id != trait_id.lower():
            raise CuratorError(f"{trait_id!r} is not a trait id")
        return self.folder(location) / f"{trait_id}.json"


def read_entry(path: Path) -> TraitEntry:
    try:
        return TraitEntry.model_validate(
            json.loads(path.read_text(encoding="utf-8-sig"))
        )
    except (OSError, ValueError, ValidationError) as error:
        raise CuratorError(f"{path.name}: {error}") from error


def write_entry(path: Path, entry: TraitEntry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(entry.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def entry_state(entry: TraitEntry) -> str:
    review = entry.review
    if review.status != "approved":
        return "draft"
    return "approved" if review.approved_sha256 == content_sha256(entry) else "edited"


def cached_markers(entry: TraitEntry, cache_dir: Path) -> dict[str, ResolvedMarker]:
    """RefSNP records from the local cache only; never a network call here."""

    def offline(url: str) -> tuple[int, bytes]:
        raise OSError("no network access from the curator")

    resolved: dict[str, ResolvedMarker] = {}
    for marker in entry.markers:
        try:
            resolved[marker.rsid] = refsnp.resolve(
                marker.rsid, cache_dir=cache_dir, fetch=offline
            )
        except (OSError, ValueError, NotImplementedError):
            continue
    return resolved


def checks_for(entry: TraitEntry, paths: CuratorPaths) -> list[CheckItem]:
    """The automatic checks; an uncached marker is a warning, not an error."""
    items = []
    for result in check_entry(entry, cached_markers(entry, paths.cache_dir)):
        level = result.level
        message = result.message
        if result.name == "marker_unresolved":
            level = "warning"
            message += " (no cached RefSNP record; run the pipeline to fetch it)"
        items.append(CheckItem(name=result.name, level=level, message=message))
    return items


def summarize(
    location: EntryLocation, path: Path, entry: TraitEntry, checks: list[CheckItem]
) -> EntrySummary:
    return EntrySummary(
        trait_id=entry.id,
        name=entry.name,
        category=entry.category,
        location=location,
        state=entry_state(entry),  # type: ignore[arg-type]
        method=entry.provenance.method,
        run_id=entry.provenance.run_id,
        drafted_at=entry.provenance.drafted_at,
        reviewer=entry.review.reviewer,
        approved_at=entry.review.approved_at,
        errors=sum(check.level == "error" for check in checks),
        warnings=sum(check.level == "warning" for check in checks),
        modified_at=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
    )


def list_entries(paths: CuratorPaths) -> list[EntrySummary]:
    """Every entry file in the three folders; unreadable files are skipped."""
    summaries = []
    for location in LOCATIONS:
        folder = paths.folder(location)
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                entry = read_entry(path)
            except CuratorError:
                continue
            summaries.append(summarize(location, path, entry, checks_for(entry, paths)))
    return summaries


def get_entry(
    paths: CuratorPaths, location: EntryLocation, trait_id: str
) -> EntryDetail:
    path = paths.path(location, trait_id)
    if not path.is_file():
        raise CuratorError(f"no {location} entry {trait_id}")
    entry = read_entry(path)
    checks = checks_for(entry, paths)
    return EntryDetail(
        summary=summarize(location, path, entry, checks),
        entry=entry,
        preview=trait_detail(entry),
        checks=checks,
        content_sha256=content_sha256(entry),
    )


def save_entry(
    paths: CuratorPaths, location: EntryLocation, trait_id: str, entry: TraitEntry
) -> EntryDetail:
    """Write an edited entry as a draft; approval is a separate, explicit step."""
    if entry.id != trait_id:
        raise CuratorError(f"the entry id {entry.id!r} must match {trait_id!r}")
    path = paths.path(location, trait_id)
    if not path.is_file():
        raise CuratorError(f"no {location} entry {trait_id}")
    write_entry(path, entry.model_copy(update={"review": Review()}))
    return get_entry(paths, location, trait_id)


def approve_entry(
    paths: CuratorPaths,
    location: EntryLocation,
    trait_id: str,
    reviewer: str,
    catalog: CatalogName = "pipeline",
    force: bool = False,
) -> tuple[EntrySummary, Path, str]:
    """Bind the entry to its content hash and place it in the catalog folder.

    A draft file is removed after approval; the run folder keeps the first pass.
    Returns the summary, the written path and the approved content hash."""
    source = paths.path(location, trait_id)
    if not source.is_file():
        raise CuratorError(f"no {location} entry {trait_id}")
    entry = read_entry(source)
    checks = checks_for(entry, paths)
    errors = [check.message for check in checks if check.level == "error"]
    if errors and not force:
        raise CuratorError(
            "the automatic checks report errors; fix them or approve with force: "
            + "; ".join(errors)
        )
    approved = approve(entry, reviewer)
    target = paths.path(catalog, trait_id)
    write_entry(target, approved)
    if location == "drafts" and source != target:
        source.unlink()
    digest = approved.review.approved_sha256 or ""
    return summarize(catalog, target, approved, checks), target, digest


# --- terminal path ----------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.curator",
        description="List, check and approve trait entries from the terminal.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="every entry with its location and state")
    check = commands.add_parser("check", help="run the automatic checks")
    check.add_argument("location", choices=LOCATIONS)
    check.add_argument("trait_id")
    approve_cmd = commands.add_parser("approve", help="approve into a catalog")
    approve_cmd.add_argument("trait_id")
    approve_cmd.add_argument("--reviewer", required=True, help="your name")
    approve_cmd.add_argument(
        "--from", dest="location", choices=LOCATIONS, default="drafts"
    )
    approve_cmd.add_argument(
        "--catalog", choices=("pipeline", "manual"), default="pipeline"
    )
    approve_cmd.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    paths = CuratorPaths.from_env()
    try:
        if args.command == "list":
            for item in list_entries(paths):
                print(
                    f"{item.location:8} {item.state:8} {item.trait_id:24} "
                    f"errors={item.errors} warnings={item.warnings}"
                )
        elif args.command == "check":
            detail = get_entry(paths, args.location, args.trait_id)
            for outcome in detail.checks:
                print(f"{outcome.level:7} {outcome.name}: {outcome.message}")
            print(f"state={detail.summary.state} sha256={detail.content_sha256}")
            return 1 if detail.summary.errors else 0
        else:
            summary, target, digest = approve_entry(
                paths,
                args.location,
                args.trait_id,
                args.reviewer,
                args.catalog,
                args.force,
            )
            print(f"approved {summary.trait_id} -> {target} ({digest[:12]})")
    except CuratorError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
