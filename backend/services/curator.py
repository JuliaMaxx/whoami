"""The curator's file operations: list, read, save, check, diff and approve entries.

Entries live in ``curation/drafts/<method>/`` (separate working drafts,
never served), ``data/catalog/pipeline/`` and ``data/catalog/manual/`` (served
only while approved and unedited). Approval writes the content hash into the
review block; the terminal path (``python -m backend.services.curator``) and
the HTTP routes share these functions.

A manual draft may be half-written: it is read and saved in the entry's shape
(``DraftEntry``) with a list of what is still missing, and cannot be approved
until nothing is. Pipeline and manual entries never cross: pipeline output
never replaces a manual draft, and an entry keeps its method when saved."""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from backend.models.api import (
    ActiveRunInfo,
    CatalogName,
    CheckItem,
    Coverage,
    EntryDetail,
    EntryLocation,
    EntrySummary,
    RunStatus,
    RunSummary,
)
from backend.models.common import TraitCategory
from backend.models.draft import (
    DraftEntry,
    MissingItem,
    empty_draft,
    missing,
    to_entry,
)
from backend.models.trait import (
    Review,
    TraitEntry,
    approve,
    content_sha256,
    entry_json,
    linked_paths,
)
from backend.services.catalog import CATALOG_ROOT, trait_detail
from backend.services.draft_storage import draft_files, draft_method, draft_path
from backend.services.experiment.diff import diff_entries
from backend.services.research import refsnp
from backend.services.research.checks import check_entry
from backend.services.research.run import (
    CACHE_DIR,
    DRAFTS_DIR,
    INPUTS_FILE,
    ROOT,
    RUNNING,
    RUNS_DIR,
)
from backend.services.research.types import (
    Effect,
    ResolvedMarker,
    RunInputs,
    RunRecord,
)
from backend.services.thesis_storage import thesis_path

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


class EntryConflict(CuratorError):
    """The request would replace a file it must not: a draft that already
    exists, a first pass already taken, or a manual draft that pipeline output
    would overwrite."""


FIRST_PASS_DIR = thesis_path(ROOT, "first-pass")


STALE_MESSAGE = (
    "the file changed on disk since you opened it (content sha256 {actual}, "
    "you opened {expected}); reload it and review it again"
)


def require_unchanged(entry: TraitEntry | str, expected_sha256: str | None) -> None:
    """Refuse when ``expected_sha256`` is given and differs from the entry's
    content hash (the ``content_sha256`` an entry detail reports; a hash may
    be passed instead of the entry)."""
    if expected_sha256 is None:
        return
    actual = entry if isinstance(entry, str) else content_sha256(entry)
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
    first_pass_dir: Path = FIRST_PASS_DIR

    @classmethod
    def from_env(cls) -> "CuratorPaths":
        return cls(
            catalog_root=_env_folder("WHOAMI_CATALOG_ROOT", CATALOG_ROOT),
            drafts_dir=_env_folder("WHOAMI_DRAFTS_DIR", DRAFTS_DIR),
            cache_dir=_env_folder("WHOAMI_REFSNP_CACHE", CACHE_DIR),
            runs_dir=_env_folder("WHOAMI_RUNS_DIR", RUNS_DIR),
            first_pass_dir=_env_folder("WHOAMI_FIRST_PASS_DIR", FIRST_PASS_DIR),
        )

    def folder(self, location: EntryLocation) -> Path:
        if location == "drafts":
            return self.drafts_dir
        return self.catalog_root / location

    def path(
        self, location: EntryLocation, trait_id: str, method: CatalogName | None = None
    ) -> Path:
        if not trait_id.replace("_", "").isalnum() or trait_id != trait_id.lower():
            raise EntryNotFound(f"{trait_id!r} is not a trait id")
        if location != "drafts":
            return self.folder(location) / f"{trait_id}.json"
        if method is not None:
            return draft_path(self.drafts_dir, trait_id, method)
        # Existing callers may omit the method when only one draft exists.
        legacy = self.drafts_dir / f"{trait_id}.json"
        if legacy.is_file() and draft_method(legacy) is None:
            return legacy
        candidates = [
            path
            for name in CATALOGS
            if (path := draft_path(self.drafts_dir, trait_id, name)).is_file()
        ]
        if len(candidates) > 1:
            raise EntryConflict(
                f"both drafts of {trait_id} exist; specify manual or pipeline"
            )
        return (
            candidates[0]
            if candidates
            else draft_path(self.drafts_dir, trait_id, "pipeline")
        )


def read_entry(path: Path) -> TraitEntry:
    try:
        return TraitEntry.model_validate(
            json.loads(path.read_text(encoding="utf-8-sig"))
        )
    except (OSError, ValueError, ValidationError) as error:
        raise EntryInvalid(f"{path.name}: {error}") from error


def write_entry(path: Path, entry: TraitEntry | DraftEntry) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(entry_json(entry), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


@dataclass
class Loaded:
    """One entry file: the complete entry when it is one, the editable form
    of a manual entry, and what a half-written manual draft still lacks."""

    entry: TraitEntry | None
    draft: DraftEntry | None
    missing: list[MissingItem]

    @property
    def review(self) -> Review:
        if self.entry is not None:
            return self.entry.review
        assert self.draft is not None
        return self.draft.review

    @property
    def method(self) -> str:
        if self.entry is not None:
            return self.entry.provenance.method
        assert self.draft is not None
        return self.draft.provenance.method

    @property
    def sha256(self) -> str:
        """The content hash: of the complete entry, else of the draft."""
        if self.entry is not None:
            return content_sha256(self.entry)
        assert self.draft is not None
        return content_sha256(self.draft)


def load(path: Path) -> Loaded:
    """A complete entry, or a half-written manual draft in the entry's shape;
    ``EntryInvalid`` for anything else (bad JSON, a broken pipeline entry)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise EntryInvalid(f"{path.name}: {error}") from error
    try:
        entry = TraitEntry.model_validate(data)
    except ValidationError as error:
        provenance = data.get("provenance") if isinstance(data, dict) else None
        if not (isinstance(provenance, dict) and provenance.get("method") == "manual"):
            raise EntryInvalid(f"{path.name}: {error}") from error
        try:
            draft = DraftEntry.model_validate(data)
        except ValidationError as loose:
            raise EntryInvalid(
                f"{path.name}: not even the shape of an entry: {loose}"
            ) from loose
        items = missing(draft)
        # Complete once blank optional values are left out ("doi": "").
        return Loaded(None if items else to_entry(draft), draft, items)
    manual = entry.provenance.method == "manual"
    return Loaded(entry, DraftEntry.from_entry(entry) if manual else None, [])


def file_sha256(path: Path) -> str:
    """What a save or a delete compares: the content hash, or for a file that
    is not an entry the SHA-256 of its bytes."""
    try:
        return load(path).sha256
    except EntryInvalid:
        return hashlib.sha256(path.read_bytes()).hexdigest()


def review_state(review: Review, sha256: str) -> str:
    if review.status != "approved":
        return "draft"
    return "approved" if review.approved_sha256 == sha256 else "edited"


def entry_state(entry: TraitEntry) -> str:
    return review_state(entry.review, content_sha256(entry))


def missing_message(items: list[MissingItem]) -> str:
    shown = "; ".join(item.message for item in items[:5])
    more = f"; and {len(items) - 5} more" if len(items) > 5 else ""
    return f"{len(items)} things are still missing: {shown}{more}"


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
    entry's run folder is a warning for pipeline entries and ignored for manual
    entries; a record that does not support the marker stays an error."""
    run_dir = run_folder(entry, paths.runs_dir)
    items = []
    resolved = cached_markers(entry, paths.cache_dir, run_dir)
    for result in check_entry(entry, resolved, effect=run_effect(run_dir)):
        level = result.level
        message = result.message
        if result.name == "marker_unresolved":
            if entry.provenance.method == "manual":
                continue
            level = "warning"
            message += (
                " (no RefSNP record in the cache or the entry's run folder; run "
                "the pipeline to fetch it)"
            )
        items.append(CheckItem(name=result.name, level=level, message=message))
    return items


def summarize(
    location: EntryLocation,
    path: Path,
    entry: TraitEntry | Loaded,
    checks: list[CheckItem],
) -> EntrySummary:
    loaded = entry if isinstance(entry, Loaded) else Loaded(entry, None, [])
    item = loaded.entry or loaded.draft
    assert item is not None
    sha256 = loaded.sha256
    return EntrySummary(
        trait_id=item.id,
        name=item.name or item.id,
        category=item.category,
        location=location,
        state=review_state(loaded.review, sha256),  # type: ignore[arg-type]
        method=item.provenance.method,
        run_id=item.provenance.run_id,
        drafted_at=item.provenance.drafted_at,
        reviewer=item.review.reviewer,
        approved_at=item.review.approved_at,
        errors=sum(check.level == "error" for check in checks),
        # Unlinked fields are a coverage figure ("23 of 58 fields linked"),
        # shown on their own: counted here they would bury the real warnings.
        warnings=sum(
            check.level == "warning" and check.name != "unlinked_field"
            for check in checks
        ),
        modified_at=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
        missing=len(loaded.missing),
        content_sha256=sha256,
        rsids=[marker.rsid.lower() for marker in item.markers if marker.rsid],
    )


def invalid_summary(
    location: EntryLocation, path: Path, error: CuratorError
) -> EntrySummary:
    """A file that does not parse stays visible with its error instead of vanishing."""
    return EntrySummary(
        content_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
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


def same_as_approved(
    paths: CuratorPaths, location: EntryLocation, loaded: Loaded
) -> bool | None:
    """For a draft: whether its content is the approved entry of the catalog
    it would be approved into (None when that catalog has no such entry)."""
    if location != "drafts" or loaded.entry is None:
        return None
    entry = loaded.entry
    approved = paths.path(entry.provenance.method, entry.id)
    if not approved.is_file():
        return None
    try:
        other = load(approved).entry
    except CuratorError:
        return None
    if other is None:
        return None
    return content_sha256(other) == content_sha256(entry)


def list_entries(paths: CuratorPaths) -> list[EntrySummary]:
    """Working drafts and catalog entries; unreadable files are listed as
    "invalid" with the parse error."""
    summaries = []
    for location in LOCATIONS:
        folder = paths.folder(location)
        if not folder.is_dir():
            continue
        files = (
            draft_files(folder)
            if location == "drafts"
            else [(path, None) for path in sorted(folder.glob("*.json"))]
        )
        for path, method in files:
            try:
                loaded = load(path)
                if method and loaded.method != method:
                    raise EntryInvalid(
                        f"a {loaded.method} entry is stored in {method} drafts"
                    )
            except CuratorError as error:
                summary = invalid_summary(location, path, error)
                summary.method = method
                summaries.append(summary)
                continue
            checks = checks_for(loaded.entry, paths) if loaded.entry else []
            summary = summarize(location, path, loaded, checks)
            summary.same_as_approved = same_as_approved(paths, location, loaded)
            summaries.append(summary)
    return summaries


def coverage(entry: TraitEntry | DraftEntry) -> Coverage:
    linked, unlinked = linked_paths(entry)
    return Coverage(linked=len(linked), total=len(linked) + len(unlinked))


def get_entry(
    paths: CuratorPaths,
    location: EntryLocation,
    trait_id: str,
    method: CatalogName | None = None,
) -> EntryDetail:
    path = paths.path(location, trait_id, method)
    if not path.is_file():
        raise EntryNotFound(f"no {location} entry {trait_id}")
    loaded = load(path)
    if location == "drafts" and method and loaded.method != method:
        raise EntryInvalid(f"a {loaded.method} entry is stored in {method} drafts")
    entry = loaded.entry
    checks = checks_for(entry, paths) if entry is not None else []
    shown = entry or loaded.draft
    assert shown is not None
    summary = summarize(location, path, loaded, checks)
    summary.same_as_approved = same_as_approved(paths, location, loaded)
    return EntryDetail(
        summary=summary,
        entry=entry,
        draft=loaded.draft,
        preview=trait_detail(entry) if entry is not None else None,
        checks=checks,
        missing=loaded.missing,
        coverage=coverage(shown),
        content_sha256=loaded.sha256,
        first_pass_taken=manual_first_pass(paths, trait_id).is_file(),
    )


def save_entry(
    paths: CuratorPaths,
    location: EntryLocation,
    trait_id: str,
    entry: TraitEntry | None = None,
    expected_sha256: str | None = None,
    draft: DraftEntry | None = None,
    method: CatalogName | None = None,
) -> EntryDetail:
    """Write an edited entry; approval is a separate, explicit step.

    ``entry`` is a complete entry; ``draft`` the editable form of a manual
    entry, which only a draft may save half-written (a catalog file must be
    complete). The file's previous review block is kept (whatever the
    request sent), so an approved entry whose content changed reads as
    "edited" (needs re-approval) and the catalog stops serving it; a draft
    stays a draft. An entry keeps its method. With ``expected_sha256`` (the
    hash of the version the curator opened) the save is refused when the file
    on disk has changed since; a file that does not parse has no hash to
    compare and is simply repaired."""
    if (entry is None) == (draft is None):
        raise EntryInvalid("send either a complete entry or a manual draft")
    item: TraitEntry | DraftEntry = entry or draft  # type: ignore[assignment]
    if item.id != trait_id:
        raise EntryInvalid(f"the entry id {item.id!r} must match {trait_id!r}")
    if draft is not None:
        if draft.provenance.method != "manual":
            raise EntryInvalid("only a manual entry is saved in its draft form")
        items = missing(draft)
        if not items:
            item = to_entry(draft)
        elif location != "drafts":
            raise EntryInvalid(
                f"a catalog entry must be complete: {missing_message(items)}"
            )
    if location == "drafts" and method and item.provenance.method != method:
        raise EntryInvalid(
            f"a {item.provenance.method} draft cannot be saved as {method}"
        )
    path = paths.path(location, trait_id, method)
    if not path.is_file():
        raise EntryNotFound(f"no {location} entry {trait_id}")
    try:
        on_disk = load(path)
    except EntryInvalid:
        review = Review()  # the file on disk was broken; the save repairs it
    else:
        require_unchanged(on_disk.sha256, expected_sha256)
        if on_disk.method != item.provenance.method:
            raise EntryInvalid(
                f"{trait_id} is a {on_disk.method} entry and stays one; "
                f"a {item.provenance.method} entry cannot be saved over it"
            )
        review = on_disk.review
    write_entry(path, item.model_copy(update={"review": review}))
    return get_entry(paths, location, trait_id, method)


def create_draft(
    paths: CuratorPaths, trait_id: str, name: str, category: TraitCategory
) -> EntryDetail:
    """A new, empty manual draft in the drafts folder."""
    path = paths.path("drafts", trait_id, "manual")
    if path.exists():
        raise EntryConflict(f"a manual draft of {trait_id} already exists")
    write_entry(path, empty_draft(trait_id, name.strip(), category))
    return get_entry(paths, "drafts", trait_id, "manual")


def delete_draft(
    paths: CuratorPaths,
    trait_id: str,
    expected_sha256: str,
    method: CatalogName | None = None,
) -> None:
    """Delete a draft file for good: either method, a broken file too. Run
    folders and first-pass copies stay. Refused when the file changed since
    the curator opened it (``expected_sha256`` as the list or detail gave it)."""
    path = paths.path("drafts", trait_id, method)
    if not path.is_file():
        raise EntryNotFound(f"no draft {trait_id}")
    require_unchanged(file_sha256(path), expected_sha256)
    path.unlink()


def manual_first_pass(paths: CuratorPaths, trait_id: str) -> Path:
    """Where the first pass of a manual draft is kept."""
    return paths.first_pass_dir / "manual" / f"{trait_id}.json"


def take_first_pass(paths: CuratorPaths, trait_id: str) -> Path:
    """Copy a complete manual draft to ``thesis/first-pass/manual/<id>.json``, the
    experiment's untouched first version. Taken once: an existing copy is
    never replaced."""
    path = paths.path("drafts", trait_id, "manual")
    if not path.is_file():
        raise EntryNotFound(f"no draft {trait_id}")
    loaded = load(path)
    if loaded.method != "manual":
        raise EntryInvalid(
            "only a manual draft has a first pass to take; a pipeline draft's is "
            "the draft.json of its run"
        )
    if loaded.entry is None:
        raise EntryInvalid(
            f"the first pass must be complete: {missing_message(loaded.missing)}"
        )
    target = manual_first_pass(paths, trait_id)
    if target.exists():
        raise EntryConflict(
            f"the first pass of {trait_id} was already taken ({target.name}); it "
            "is taken once and never replaced"
        )
    write_entry(target, loaded.entry)
    return target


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
    method: CatalogName | None = None,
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
    source = paths.path(location, trait_id, method)
    if not source.is_file():
        raise EntryNotFound(f"no {location} entry {trait_id}")
    loaded = load(source)
    if location == "drafts" and method and loaded.method != method:
        raise EntryInvalid(f"a {loaded.method} entry is stored in {method} drafts")
    require_unchanged(loaded.sha256, expected_sha256)
    if loaded.entry is None:
        raise EntryInvalid(
            f"the draft cannot be approved yet: {missing_message(loaded.missing)}"
        )
    entry = loaded.entry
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


def run_researched(folder: Path, record: RunRecord) -> bool:
    """Whether a redraft has this saved run's research to read: every search
    was made. A run saved before the ``researched`` flag existed counts when
    it wrote a draft or was killed while drafting (it was saved at that point,
    without a completion time)."""
    return (
        record.researched
        or (folder / "draft.json").is_file()
        or record.completed_at is None
    )


def read_inputs(folder: Path) -> RunInputs | None:
    try:
        return RunInputs.model_validate_json((folder / INPUTS_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def shown_run(folder: Path, record: RunRecord) -> bool:
    """Whether a saved run belongs in the Runs tab: one that finished.
    Failed and cancelled runs, and discoveries (no drafter, no draft: they
    only made suggestions), are no longer kept; older folders of them are
    left on disk but not listed."""
    if record.error or record.cancelled or record.completed_at is None:
        return False
    return record.drafter is not None or (folder / "draft.json").is_file()


def list_runs(paths: CuratorPaths, trait_id: str) -> list[RunSummary]:
    """The trait's finished runs, and the one going on, newest first; an
    unreadable run is skipped."""
    paths.path("drafts", trait_id, "pipeline")  # validate the trait id
    summaries = []
    records: dict[str, tuple[Path, RunRecord]] = {}
    folders = paths.runs_dir.glob(f"{trait_id}-*") if paths.runs_dir.is_dir() else []
    for folder in folders:
        try:
            record = read_run(folder)
        except (OSError, ValueError):
            continue
        # "eye_color-..." matches "eye_color_shade-"
        if record.trait_id == trait_id and shown_run(folder, record):
            records[record.run_id] = (folder, record)
    # A run going on here: its live record, also before it saved a run.json.
    for going in list(RUNNING.values()):
        if going.trait_id == trait_id:
            records[going.run_id] = (paths.runs_dir / going.run_id, going.record)
    for run_id, (folder, record) in records.items():
        active = RUNNING.get(run_id)
        draft = folder / "draft.json"
        inputs = read_inputs(folder) if active is None else None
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
                    record.llm.model
                    if record.drafter == "llm" and record.llm
                    else active.model if active is not None else None
                ),
                sections=sections,
                template_slots=record.tally.get("slots_template", 0),
                has_draft=draft.is_file(),
                finished=record.completed_at is not None,
                # A run still going says so itself; a saved one by the rule.
                researched=(
                    record.researched
                    if active is not None
                    else run_researched(folder, record)
                ),
                drafting=active is not None,
                error=record.error,
                metrics=record.metrics,
                status=run_status(record, active is not None),
                warning_count=len(record.warnings),
                check_errors=sum(c.level == "error" for c in record.checks),
                check_warnings=sum(c.level == "warning" for c in record.checks),
                seed=inputs.seed if inputs else None,
                limit=inputs.limit if inputs else None,
            )
        )
    return sorted(summaries, key=lambda summary: summary.started_at, reverse=True)


def run_status(record: RunRecord, running: bool) -> RunStatus:
    if running:
        return "running"
    if record.cancelled:
        return "cancelled"
    if record.error or record.completed_at is None:
        return "failed"  # an error, or stopped without one (killed)
    if record.warnings or record.checks:
        return "warnings"
    return "ok"


def active_runs() -> list[ActiveRunInfo]:
    """The runs going on in this API, oldest first."""
    return sorted(
        (
            ActiveRunInfo(
                run_id=active.run_id,
                kind=active.kind,
                trait_id=active.trait_id,
                trait_name=active.trait_name,
                model=active.model,
                started_at=active.started_at,
                step=active.step,
                cancelling=active.cancel.is_set(),
            )
            for active in list(RUNNING.values())
        ),
        key=lambda info: info.started_at,
    )


def run_record(paths: CuratorPaths, run_id: str) -> RunRecord:
    """A run's full record: live while it runs here, else its run.json."""
    active = RUNNING.get(run_id)
    if active is not None:
        for _ in range(3):  # its thread may change a dict during the copy
            try:
                return active.record.model_copy(deep=True)
            except RuntimeError:
                continue
        return active.record
    folder = run_path(paths, run_id)
    try:
        return read_run(folder)
    except (OSError, ValueError) as error:
        raise EntryInvalid(f"run {run_id}: run.json is unreadable") from error


def run_draft(paths: CuratorPaths, run_id: str) -> TraitEntry:
    draft = run_path(paths, run_id) / "draft.json"
    if not draft.is_file():
        raise EntryNotFound(f"run {run_id} wrote no draft")
    return read_entry(draft)


def approved_run_id(paths: CuratorPaths, trait_id: str) -> str | None:
    """The run the trait's approved pipeline entry was drafted by."""
    path = paths.path("pipeline", trait_id)
    if not path.is_file():
        return None
    try:
        entry = load(path).entry
    except CuratorError:
        return None
    return entry.provenance.run_id if entry else None


def delete_run(paths: CuratorPaths, run_id: str) -> None:
    """Remove a saved run's folder for good. Not while it runs, and not the
    run the approved entry came from (its research backs that entry)."""
    if run_id in RUNNING:
        raise EntryConflict(f"run {run_id} is still running; cancel it first")
    folder = run_path(paths, run_id)
    try:
        record = read_run(folder)
    except (OSError, ValueError):
        record = None
    if record is not None and approved_run_id(paths, record.trait_id) == run_id:
        raise EntryConflict(
            f"run {run_id} drafted the approved entry; it stays as its record"
        )
    shutil.rmtree(folder)


def use_run_draft(paths: CuratorPaths, run_id: str) -> EntrySummary:
    """Copy a run's draft over the trait's draft in the drafts folder; never
    over a manual draft, nor over a file that cannot be read (it may be one)."""
    entry = run_draft(paths, run_id)
    if entry.provenance.method != "pipeline":
        raise EntryInvalid("only a pipeline run can supply the pipeline draft")
    target = paths.path("drafts", entry.id, "pipeline")
    if target.exists() and draft_method(target) != "pipeline":
        raise EntryConflict(
            f"drafts/{entry.id}.json is a manual draft or cannot be read: "
            "pipeline output only replaces a pipeline draft (delete the file "
            "first to use this draft)"
        )
    write_entry(target, entry)
    return get_entry(paths, "drafts", entry.id, "pipeline").summary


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


def first_pass_path(
    paths: CuratorPaths, trait_id: str, method: CatalogName | None = None
) -> Path:
    """The draft to compare: the drafts folder file, else the run's first pass
    (``runs/<run_id>/draft.json``) of the catalog entry."""
    draft = paths.path("drafts", trait_id, method)
    if draft.is_file():
        return draft
    if method == "manual" and manual_first_pass(paths, trait_id).is_file():
        return manual_first_pass(paths, trait_id)
    for catalog in ((method,) if method else CATALOGS):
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
    draft_path = first_pass_path(
        paths, trait_id, read_entry(approved_path).provenance.method
    )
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
    check.add_argument("--method", choices=CATALOGS, default=None)
    diff = commands.add_parser(
        "diff", help="slot-level changes from the draft to the catalog entry"
    )
    diff.add_argument("trait_id")
    diff.add_argument("--catalog", choices=CATALOGS, default=None)
    approve_cmd = commands.add_parser("approve", help="approve into a catalog")
    approve_cmd.add_argument("trait_id")
    approve_cmd.add_argument("--reviewer", required=True, help="your name")
    approve_cmd.add_argument("--method", choices=CATALOGS, default=None)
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
                    f"errors={item.errors} warnings={item.warnings} "
                    f"method={item.method or 'unknown'}"
                    + (f" {item.error}" if item.error else "")
                )
        elif args.command == "diff":
            for line in diff_entry(paths, args.trait_id, args.catalog):
                print(line)
        elif args.command == "check":
            detail = get_entry(paths, args.location, args.trait_id, args.method)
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
                args.method,
            )
            print(f"approved {summary.trait_id} -> {target} ({digest[:12]})")
    except CuratorError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
