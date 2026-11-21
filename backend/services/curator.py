"""The curator's file operations: list, read, save, check, diff and approve entries.

Entries live in three places: ``curation/drafts/`` (pipeline output, never
served), ``data/catalog/pipeline/`` and ``data/catalog/manual/`` (served only
while approved and unedited). Approval writes the content hash into the review
block; the terminal path (``python -m backend.services.curator``) and the HTTP
routes share these functions."""

import argparse
import json
import os
import sys
import tempfile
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
    RunSummary,
)
from backend.models.trait import Review, TraitEntry, approve, content_sha256
from backend.services.catalog import CATALOG_ROOT, trait_detail
from backend.services.experiment.diff import diff_entries
from backend.services.research import refsnp
from backend.services.research.checks import check_entry
from backend.services.research.run import (
    CACHE_DIR,
    DRAFTS_DIR,
    INPUTS_FILE,
    RUNNING,
    RUNS_DIR,
)
from backend.services.research.types import (
    Effect,
    ResolvedMarker,
    RunInputs,
    RunRecord,
)

LOCATIONS: tuple[EntryLocation, ...] = ("drafts", "pipeline", "manual")
CATALOGS: tuple[CatalogName, ...] = ("pipeline", "manual")


class CuratorError(ValueError):
    """A request the curator cannot carry out; the message is shown as is.

    The routes map the subclasses to status codes (404, 422, 409)."""


class EntryNotFound(CuratorError):
    """No entry file at that location, or the id cannot name one."""


class EntryInvalid(CuratorError):
    """The file or the request does not hold a usable entry (bad JSON, wrong id,
    a catalog that does not match the entry's provenance, no reviewer)."""


class ApprovalConflict(CuratorError):
    """Approval refused by the current state: check errors, or an approved file
    of the same id that the request did not ask to overwrite."""


class EntryChanged(CuratorError):
    """The file on disk no longer has the content hash the curator opened, so a
    save or an approval would act on text nobody reviewed."""


STALE_MESSAGE = (
    "the file changed on disk since you opened it (content sha256 {actual}, "
    "you opened {expected}); reload it and review it again"
)


def require_unchanged(entry: TraitEntry, expected_sha256: str | None) -> None:
    """Refuse when ``expected_sha256`` is given and differs from the entry's
    content hash (the ``content_sha256`` an entry detail reports)."""
    if expected_sha256 is None:
        return
    actual = content_sha256(entry)
    if actual != expected_sha256.strip().lower():
        raise EntryChanged(
            STALE_MESSAGE.format(actual=actual[:12], expected=expected_sha256[:12])
        )


def _env_folder(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).resolve() if value else default


@dataclass(frozen=True)
class CuratorPaths:
    catalog_root: Path = CATALOG_ROOT
    drafts_dir: Path = DRAFTS_DIR
    cache_dir: Path = CACHE_DIR
    runs_dir: Path = RUNS_DIR

    @classmethod
    def from_env(cls) -> "CuratorPaths":
        return cls(
            catalog_root=_env_folder("WHOAMI_CATALOG_ROOT", CATALOG_ROOT),
            drafts_dir=_env_folder("WHOAMI_DRAFTS_DIR", DRAFTS_DIR),
            cache_dir=_env_folder("WHOAMI_REFSNP_CACHE", CACHE_DIR),
            runs_dir=_env_folder("WHOAMI_RUNS_DIR", RUNS_DIR),
        )

    def folder(self, location: EntryLocation) -> Path:
        if location == "drafts":
            return self.drafts_dir
        return self.catalog_root / location

    def path(self, location: EntryLocation, trait_id: str) -> Path:
        if not trait_id.replace("_", "").isalnum() or trait_id != trait_id.lower():
            raise EntryNotFound(f"{trait_id!r} is not a trait id")
        return self.folder(location) / f"{trait_id}.json"


def read_entry(path: Path) -> TraitEntry:
    try:
        return TraitEntry.model_validate(
            json.loads(path.read_text(encoding="utf-8-sig"))
        )
    except (OSError, ValueError, ValidationError) as error:
        raise EntryInvalid(f"{path.name}: {error}") from error


def write_entry(path: Path, entry: TraitEntry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(entry.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def entry_state(entry: TraitEntry) -> str:
    review = entry.review
    if review.status != "approved":
        return "draft"
    return "approved" if review.approved_sha256 == content_sha256(entry) else "edited"


def run_folder(entry: TraitEntry, runs_dir: Path) -> Path | None:
    """``runs/<provenance.run_id>`` when the id is a plain folder name."""
    run_id = entry.provenance.run_id
    if not run_id or Path(run_id).name != run_id or run_id in {".", ".."}:
        return None
    return runs_dir / run_id


def cached_markers(
    entry: TraitEntry, cache_dir: Path, run_dir: Path | None = None
) -> dict[str, ResolvedMarker]:
    """RefSNP records from the local cache, else from the copies the entry's run
    saved (``<run_dir>/responses/refsnp-<rsid>.json``); never a network call.

    The run copies are read through a throwaway cache, so a check never writes
    into the shared cache."""

    def offline(url: str) -> tuple[int, bytes]:
        raise OSError("no network access from the curator")

    def from_cache_or_run(url: str) -> tuple[int, bytes]:
        name = "rs" + url.rstrip("/").rsplit("/", 1)[-1]
        for path in (
            cache_dir / f"{name}.json",
            *([run_dir / "responses" / f"refsnp-{name}.json"] if run_dir else []),
        ):
            if path.is_file():
                return 200, path.read_bytes()
        raise OSError(f"no RefSNP record for {name} in the cache or the run folder")

    resolved: dict[str, ResolvedMarker] = {}
    for marker in entry.markers:
        try:
            resolved[marker.rsid] = refsnp.resolve(
                marker.rsid, cache_dir=cache_dir, fetch=offline
            )
            continue
        except (OSError, ValueError, NotImplementedError):
            if run_dir is None or not (run_dir / "responses").is_dir():
                continue
        try:
            with tempfile.TemporaryDirectory() as scratch:
                resolved[marker.rsid] = refsnp.resolve(
                    marker.rsid, cache_dir=Path(scratch), fetch=from_cache_or_run
                )
        except (OSError, ValueError, NotImplementedError):
            continue
    return resolved


def run_effect(run_dir: Path | None) -> Effect | None:
    """The effect the run's seed declared, if the run folder still has it."""
    if run_dir is None:
        return None
    try:
        inputs = RunInputs.model_validate_json(
            (run_dir / INPUTS_FILE).read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    return inputs.seed.effect


def checks_for(entry: TraitEntry, paths: CuratorPaths) -> list[CheckItem]:
    """The automatic checks. A marker with no RefSNP record in the cache or the
    entry's run folder is a warning, not an error; a record that is there but
    does not support the marker stays an error."""
    run_dir = run_folder(entry, paths.runs_dir)
    items = []
    resolved = cached_markers(entry, paths.cache_dir, run_dir)
    for result in check_entry(entry, resolved, effect=run_effect(run_dir)):
        level = result.level
        message = result.message
        if result.name == "marker_unresolved":
            level = "warning"
            message += (
                " (no RefSNP record in the cache or the entry's run folder; run "
                "the pipeline to fetch it)"
            )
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


def invalid_summary(
    location: EntryLocation, path: Path, error: CuratorError
) -> EntrySummary:
    """A file that does not parse stays visible with its error instead of vanishing."""
    return EntrySummary(
        trait_id=path.stem,
        name=path.name,
        category=None,
        location=location,
        state="invalid",
        method=None,
        run_id=None,
        drafted_at=None,
        reviewer=None,
        approved_at=None,
        errors=1,
        warnings=0,
        modified_at=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
        error=str(error),
    )


def list_entries(paths: CuratorPaths) -> list[EntrySummary]:
    """Every entry file in the three folders; unreadable files are listed as
    "invalid" with the parse error."""
    summaries = []
    for location in LOCATIONS:
        folder = paths.folder(location)
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            try:
                entry = read_entry(path)
            except CuratorError as error:
                summaries.append(invalid_summary(location, path, error))
                continue
            summaries.append(summarize(location, path, entry, checks_for(entry, paths)))
    return summaries


def get_entry(
    paths: CuratorPaths, location: EntryLocation, trait_id: str
) -> EntryDetail:
    path = paths.path(location, trait_id)
    if not path.is_file():
        raise EntryNotFound(f"no {location} entry {trait_id}")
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
    paths: CuratorPaths,
    location: EntryLocation,
    trait_id: str,
    entry: TraitEntry,
    expected_sha256: str | None = None,
) -> EntryDetail:
    """Write an edited entry; approval is a separate, explicit step.

    The file's previous review block is kept (whatever the request sent), so an
    approved entry whose content changed reads as "edited" (needs re-approval)
    and the catalog stops serving it; a draft stays a draft. With
    ``expected_sha256`` (the hash of the version the curator opened) the save
    is refused when the file on disk has changed since; a file that does not
    parse has no hash to compare and is simply repaired."""
    if entry.id != trait_id:
        raise EntryInvalid(f"the entry id {entry.id!r} must match {trait_id!r}")
    path = paths.path(location, trait_id)
    if not path.is_file():
        raise EntryNotFound(f"no {location} entry {trait_id}")
    try:
        on_disk = read_entry(path)
    except EntryInvalid:
        review = Review()  # the file on disk was broken; the save repairs it
    else:
        require_unchanged(on_disk, expected_sha256)
        review = on_disk.review
    write_entry(path, entry.model_copy(update={"review": review}))
    return get_entry(paths, location, trait_id)


def target_catalog(
    location: EntryLocation, entry: TraitEntry, catalog: CatalogName | None
) -> CatalogName:
    """The catalog an approval writes to: the requested one, else the folder the
    entry already sits in, else the one its provenance names. A manual entry
    goes to the manual catalog only, a pipeline entry to the pipeline one."""
    method = entry.provenance.method
    chosen: CatalogName = catalog or (location if location != "drafts" else method)
    if chosen != method:
        raise EntryInvalid(
            f"{entry.id} is a {method} entry; it can only be approved into the "
            f"{method} catalog, not {chosen}"
        )
    return chosen


def approve_entry(
    paths: CuratorPaths,
    location: EntryLocation,
    trait_id: str,
    reviewer: str,
    catalog: CatalogName | None = None,
    force: bool = False,
    overwrite: bool = False,
    expected_sha256: str | None = None,
) -> tuple[EntrySummary, Path, str]:
    """Bind the entry to its content hash and place it in the catalog folder.

    A draft file is removed after approval; the run folder keeps the first pass.
    An existing file of the same id in another folder is replaced only with
    ``overwrite``; approving a catalog entry in place needs no flag. With
    ``expected_sha256`` (the hash the curator reviewed) approval is refused when
    the file on disk no longer has it; the HTTP route always sends one.
    Returns the summary, the written path and the approved content hash."""
    reviewer = reviewer.strip()
    if not reviewer:
        raise EntryInvalid("approval needs a reviewer name")
    source = paths.path(location, trait_id)
    if not source.is_file():
        raise EntryNotFound(f"no {location} entry {trait_id}")
    entry = read_entry(source)
    require_unchanged(entry, expected_sha256)
    chosen = target_catalog(location, entry, catalog)
    target = paths.path(chosen, trait_id)
    if target.exists() and target.resolve() != source.resolve() and not overwrite:
        raise ApprovalConflict(
            f"the {chosen} catalog already has {target.name}; approve with "
            "overwrite to replace it"
        )
    checks = checks_for(entry, paths)
    errors = [check.message for check in checks if check.level == "error"]
    if errors and not force:
        raise ApprovalConflict(
            "the automatic checks report errors; fix them or approve with force: "
            + "; ".join(errors)
        )
    approved = approve(entry, reviewer)
    write_entry(target, approved)
    if location == "drafts" and source != target:
        source.unlink()
    digest = approved.review.approved_sha256 or ""
    return summarize(chosen, target, approved, checks), target, digest


# -- saved runs: list them, read a run's draft and use it as the trait's draft --


def run_path(paths: CuratorPaths, run_id: str) -> Path:
    """``runs/<run_id>`` when it is a plain folder name of an existing run."""
    if not run_id or Path(run_id).name != run_id or run_id in {".", ".."}:
        raise EntryNotFound(f"{run_id!r} is not a run id")
    folder = paths.runs_dir / run_id
    if not (folder / "run.json").is_file():
        raise EntryNotFound(f"no run {run_id}")
    return folder


def read_run(folder: Path) -> RunRecord:
    return RunRecord.model_validate_json((folder / "run.json").read_text("utf-8"))


def list_runs(paths: CuratorPaths, trait_id: str) -> list[RunSummary]:
    """The trait's saved runs, newest first; an unreadable run is skipped."""
    paths.path("drafts", trait_id)  # a plain trait id, or EntryNotFound
    summaries = []
    folders = paths.runs_dir.glob(f"{trait_id}-*") if paths.runs_dir.is_dir() else []
    for folder in folders:
        try:
            record = read_run(folder)
        except (OSError, ValueError):
            continue
        if record.trait_id != trait_id:
            continue  # "eye_color-..." also matches "eye_color_shade-..."
        draft = folder / "draft.json"
        sections = 0
        if draft.is_file():
            try:
                sections = len(list(read_entry(draft).sections()))
            except CuratorError:
                pass
        summaries.append(
            RunSummary(
                run_id=record.run_id,
                trait_id=record.trait_id,
                started_at=record.started_at,
                seconds=record.seconds,
                drafter=record.drafter,
                # A run whose model failed was drafted by the template.
                model=(
                    record.llm.model if record.drafter == "llm" and record.llm else None
                ),
                sections=sections,
                template_slots=record.tally.get("slots_template", 0),
                has_draft=draft.is_file(),
                finished=record.completed_at is not None,
                drafting=record.run_id in RUNNING,
                error=record.error,
                metrics=record.metrics,
            )
        )
    return sorted(summaries, key=lambda summary: summary.started_at, reverse=True)


def run_draft(paths: CuratorPaths, run_id: str) -> TraitEntry:
    draft = run_path(paths, run_id) / "draft.json"
    if not draft.is_file():
        raise EntryNotFound(f"run {run_id} wrote no draft")
    return read_entry(draft)


def use_run_draft(paths: CuratorPaths, run_id: str) -> EntrySummary:
    """Copy a run's draft over the trait's draft in the drafts folder."""
    entry = run_draft(paths, run_id)
    target = paths.path("drafts", entry.id)
    write_entry(target, entry)
    return get_entry(paths, "drafts", entry.id).summary


def drafting_seconds(paths: CuratorPaths) -> dict[str, list[float]]:
    """Per model name, how long each of its finished model drafts took. A
    draft answered from the reply cache took no model time and is left out."""
    seconds: dict[str, list[float]] = {}
    folders = paths.runs_dir.glob("*/run.json") if paths.runs_dir.is_dir() else []
    for path in folders:
        try:
            record = read_run(path.parent)
        except (OSError, ValueError):
            continue
        step = next((s for s in record.steps if s.name == "draft_llm"), None)
        if not (
            record.drafter == "llm" and record.llm and step and step.status == "ok"
        ):
            continue
        if not any(exchange.cached for exchange in record.llm.exchanges):
            seconds.setdefault(record.llm.model, []).append(step.seconds)
    return seconds


def first_pass_path(paths: CuratorPaths, trait_id: str) -> Path:
    """The draft to compare: the drafts folder file, else the run's first pass
    (``runs/<run_id>/draft.json``) of the catalog entry."""
    draft = paths.path("drafts", trait_id)
    if draft.is_file():
        return draft
    for catalog in CATALOGS:
        path = paths.path(catalog, trait_id)
        if path.is_file():
            run_id = read_entry(path).provenance.run_id
            if run_id and (paths.runs_dir / run_id / "draft.json").is_file():
                return paths.runs_dir / run_id / "draft.json"
    raise EntryNotFound(
        f"no draft of {trait_id}: neither drafts/{trait_id}.json nor a run "
        "draft.json named by the catalog entry's provenance"
    )


def diff_entry(
    paths: CuratorPaths, trait_id: str, catalog: CatalogName | None = None
) -> list[str]:
    """Slot-level difference between the draft and the catalog entry, as lines."""
    catalogs = (catalog,) if catalog else CATALOGS
    approved_path = next(
        (path for name in catalogs if (path := paths.path(name, trait_id)).is_file()),
        None,
    )
    if approved_path is None:
        raise EntryNotFound(f"no catalog entry {trait_id}")
    draft_path = first_pass_path(paths, trait_id)
    result = diff_entries(read_entry(draft_path), read_entry(approved_path))
    lines = [f"{trait_id}: {draft_path} -> {approved_path}"]
    for name, counts in (("text slots", result.texts), ("facts", result.facts)):
        lines.append(
            f"  {name}: {counts.changed} changed, {counts.added} added, "
            f"{counts.removed} removed, {counts.unchanged} unchanged"
        )
    for label, items in (
        ("findings rejected", result.findings_rejected),
        ("findings added", result.findings_added),
        ("alleles changed", result.alleles_changed),
        ("outcomes changed", result.outcomes_changed),
    ):
        lines.append(f"  {label}: {', '.join(items) if items else 'none'}")
    for change in result.changes:
        lines.append(f"  {change.change} {change.kind} {change.path}")
        if change.before is not None:
            lines.append(f"    - {change.before}")
        if change.after is not None:
            lines.append(f"    + {change.after}")
    return lines


# --- terminal path ----------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.services.curator",
        description="List, check, diff and approve trait entries from the terminal.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="every entry with its location and state")
    check = commands.add_parser("check", help="run the automatic checks")
    check.add_argument("location", choices=LOCATIONS)
    check.add_argument("trait_id")
    diff = commands.add_parser(
        "diff", help="slot-level changes from the draft to the catalog entry"
    )
    diff.add_argument("trait_id")
    diff.add_argument("--catalog", choices=CATALOGS, default=None)
    approve_cmd = commands.add_parser("approve", help="approve into a catalog")
    approve_cmd.add_argument("trait_id")
    approve_cmd.add_argument("--reviewer", required=True, help="your name")
    approve_cmd.add_argument(
        "--from", dest="location", choices=LOCATIONS, default="drafts"
    )
    approve_cmd.add_argument(
        "--catalog",
        choices=CATALOGS,
        default=None,
        help="default: the entry's own catalog (its provenance method)",
    )
    approve_cmd.add_argument("--force", action="store_true")
    approve_cmd.add_argument(
        "--overwrite", action="store_true", help="replace an approved file"
    )
    approve_cmd.add_argument(
        "--expected-sha256",
        default=None,
        help="the content sha256 you reviewed (as `check` prints it); refuse "
        "if the file has changed since",
    )
    args = parser.parse_args(argv)
    paths = CuratorPaths.from_env()
    try:
        if args.command == "list":
            for item in list_entries(paths):
                print(
                    f"{item.location:8} {item.state:8} {item.trait_id:24} "
                    f"errors={item.errors} warnings={item.warnings}"
                    + (f" {item.error}" if item.error else "")
                )
        elif args.command == "diff":
            for line in diff_entry(paths, args.trait_id, args.catalog):
                print(line)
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
                args.overwrite,
                args.expected_sha256,
            )
            print(f"approved {summary.trait_id} -> {target} ({digest[:12]})")
    except CuratorError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
