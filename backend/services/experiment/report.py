"""Tabulate the thesis measures from what the experiment leaves on disk.

Every input is optional: ``thesis/effort.csv``, ``thesis/readability.csv``,
``curation/runs/*/run.json``, the pipeline drafts, the manual first passes in
``thesis/first-pass/manual``, the two catalogs and the DNA fixtures. A
missing input gives an empty table; a malformed row or file is listed under
problems and skipped, never raised."""

import csv
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import Field, ValidationError

from backend.models.api import CatalogName, TraitAnalysisMetrics
from backend.models.trait import EDUCATIONAL, UNAVAILABLE, TraitEntry
from backend.services.catalog import Catalog, load_catalogs, read_entry
from backend.services.draft_storage import draft_path
from backend.services.evaluator import evaluate
from backend.services.ingest import decode_upload, read_upload
from backend.services.research.types import RunRecord
from backend.services.thesis_storage import run_record_files, thesis_path

from .diff import AlleleCheck, DiffResult, ExperimentModel, diff_entries
from .slots import slots

Method = Literal["manual", "pipeline"]
Phase = Literal["research", "drafting", "review", "approval"]
METHODS: tuple[Method, ...] = ("manual", "pipeline")
PHASES: tuple[Phase, ...] = ("research", "drafting", "review", "approval")
EFFORT_COLUMNS = (
    "trait_id",
    "method",
    "phase",
    "active_minutes",
    "date",
    "run_id",
    "notes",
)
READABILITY_COLUMNS = (
    "trait_id",
    "method",
    "slot",
    "score_1_to_5",
    "rated_blind",
    "rater",
    "date",
)
LOWERCASE = ("trait_id", "method", "phase", "rated_blind")
FIXTURES = "backend/tests/dna_samples/**/*_traits.*"

Row = TypeVar("Row", bound=ExperimentModel)


class EffortRow(ExperimentModel):
    trait_id: str = Field(min_length=1)
    method: Method
    phase: Phase
    active_minutes: float = Field(ge=0)
    date: str = ""
    run_id: str = ""
    notes: str = ""


class ReadabilityRow(ExperimentModel):
    trait_id: str = Field(min_length=1)
    method: Method
    slot: str = Field(min_length=1)
    score_1_to_5: int = Field(ge=1, le=5)
    rated_blind: Literal["yes", "no"]
    rater: str = ""
    date: str = ""


class Effort(ExperimentModel):
    """Active minutes of one trait curated one way, by phase."""

    trait_id: str
    method: Method
    minutes: dict[str, float]
    total: float


class EffortTotal(ExperimentModel):
    method: Method
    traits: int
    minutes: dict[str, float]
    total: float


class Readability(ExperimentModel):
    trait_id: str
    method: Method
    ratings: int
    mean_score: float
    all_blind: bool


class RunSummary(ExperimentModel):
    run_id: str
    trait_id: str
    drafter: str | None
    seconds: float
    check_errors: int
    check_warnings: int
    warnings: int
    error: str | None
    finished: bool = True  # False: killed (or still drafting) before its end
    cancelled: bool = False  # stopped by the curator, not a failure


class DraftDiff(ExperimentModel):
    trait_id: str
    method: Method
    first_pass: str  # the draft file, relative to the root
    diff: DiffResult


class Agreement(ExperimentModel):
    """One fixture through both catalogs' entry for one trait, compared by
    meaning. The two entries name their outcome keys independently, so the keys
    are shown but never compared: the entries agree when the result (the
    outcome's tone, or ``unavailable`` / ``educational``) and the reading of
    the primary marker are the same."""

    fixture: str
    trait_id: str
    manual_outcome: str
    pipeline_outcome: str
    manual_result: str
    pipeline_result: str
    manual_primary: str  # "rs671 found AG"; "" for an educational entry
    pipeline_primary: str
    agree: bool
    # rsid -> status (and genotype when found); filled only when they disagree.
    manual_markers: dict[str, str] = Field(default_factory=dict)
    pipeline_markers: dict[str, str] = Field(default_factory=dict)


class Report(ExperimentModel):
    effort: list[Effort]
    effort_totals: list[EffortTotal]
    readability: list[Readability]
    runs: list[RunSummary]
    diffs: list[DraftDiff]
    agreement: list[Agreement]
    problems: list[str]


def build_report(root: Path) -> Report:
    root = Path(root).resolve()
    problems: list[str] = []
    effort_rows = _read_csv(
        thesis_path(root, "effort.csv"), EFFORT_COLUMNS, EffortRow, problems
    )
    readability_rows = _read_csv(
        thesis_path(root, "readability.csv"),
        READABILITY_COLUMNS,
        ReadabilityRow,
        problems,
    )
    runs = _read_runs(root, problems)
    catalogs = load_catalogs(root / "data" / "catalog")
    for name, catalog in catalogs.items():
        for file_name, reason in catalog.skipped.items():
            problems.append(f"{name} catalog: {file_name} skipped ({reason})")
    effort, totals = _effort([row for _, row in effort_rows])
    ratings = _known_slots(readability_rows, catalogs, problems)
    return Report(
        effort=effort,
        effort_totals=totals,
        readability=_readability(ratings),
        runs=[_run_summary(record) for _, record in runs],
        diffs=_draft_diffs(root, catalogs, runs, problems),
        agreement=_agreement(root, catalogs, problems),
        problems=problems,
    )


# --- inputs --------------------------------------------------------------------


def _read_csv(
    path: Path, columns: tuple[str, ...], model: type[Row], problems: list[str]
) -> list[tuple[int, Row]]:
    """Valid rows with their line numbers; invalid ones become problems."""
    if not path.is_file():
        return []
    rows: list[tuple[int, Row]] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in columns if name not in (reader.fieldnames or [])]
        if missing:
            problems.append(f"{path.name}: missing columns {', '.join(missing)}")
            return []
        for number, raw in enumerate(reader, start=2):
            values = {name: (raw.get(name) or "").strip() for name in columns}
            if not any(values.values()):
                continue
            for name in LOWERCASE:
                if name in values:
                    values[name] = values[name].lower()
            try:
                rows.append((number, model.model_validate(values)))
            except ValidationError as error:
                problems.append(f"{path.name} line {number}: {_describe(error)}")
    return rows


def _read_runs(root: Path, problems: list[str]) -> list[tuple[Path, RunRecord]]:
    found: list[tuple[Path, RunRecord]] = []
    for path in run_record_files(root):
        try:
            record = RunRecord.model_validate_json(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            problems.append(f"{_relative(path, root)}: {_describe(error)}")
            continue
        found.append((path.parent, record))
    return found


def _describe(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(
            ".".join(str(part) for part in item["loc"]) + ": " + item["msg"]
            for item in error.errors()
        )
    return str(error)


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


# --- measures ------------------------------------------------------------------


def _effort(rows: list[EffortRow]) -> tuple[list[Effort], list[EffortTotal]]:
    minutes: dict[tuple[str, Method], dict[str, float]] = {}
    for row in rows:
        empty: dict[str, float] = {phase: 0.0 for phase in PHASES}
        phases = minutes.setdefault((row.trait_id, row.method), empty)
        phases[row.phase] += row.active_minutes
    effort = [
        Effort(
            trait_id=trait_id, method=method, minutes=phases, total=sum(phases.values())
        )
        for (trait_id, method), phases in sorted(minutes.items())
    ]
    totals: list[EffortTotal] = []
    for method in METHODS:
        mine = [item for item in effort if item.method == method]
        if mine:
            totals.append(
                EffortTotal(
                    method=method,
                    traits=len(mine),
                    minutes={
                        phase: sum(item.minutes[phase] for item in mine)
                        for phase in PHASES
                    },
                    total=sum(item.total for item in mine),
                )
            )
    return effort, totals


def _known_slots(
    rows: list[tuple[int, ReadabilityRow]],
    catalogs: dict[CatalogName, Catalog],
    problems: list[str],
) -> list[ReadabilityRow]:
    """Ratings whose slot is a text of the approved entry they rate; the rest
    are listed as problems and left out of the means."""
    known: dict[tuple[str, Method], set[str]] = {}
    kept: list[ReadabilityRow] = []
    for number, row in rows:
        entry = catalogs[row.method].traits.get(row.trait_id)
        where = f"readability.csv line {number}"
        if entry is None:
            problems.append(f"{where}: no approved {row.method} entry {row.trait_id!r}")
            continue
        names = known.setdefault((row.trait_id, row.method), set(slots(entry)))
        if row.slot not in names:
            problems.append(
                f"{where}: unknown slot {row.slot!r} for the {row.method} entry "
                f"{row.trait_id!r}"
            )
            continue
        kept.append(row)
    return kept


def _readability(rows: list[ReadabilityRow]) -> list[Readability]:
    grouped: dict[tuple[str, Method], list[ReadabilityRow]] = {}
    for row in rows:
        grouped.setdefault((row.trait_id, row.method), []).append(row)
    return [
        Readability(
            trait_id=trait_id,
            method=method,
            ratings=len(items),
            mean_score=round(sum(item.score_1_to_5 for item in items) / len(items), 2),
            all_blind=all(item.rated_blind == "yes" for item in items),
        )
        for (trait_id, method), items in sorted(grouped.items())
    ]


def _run_summary(record: RunRecord) -> RunSummary:
    return RunSummary(
        run_id=record.run_id,
        trait_id=record.trait_id,
        drafter=record.drafter,
        seconds=record.seconds,
        check_errors=sum(check.level == "error" for check in record.checks),
        check_warnings=sum(check.level == "warning" for check in record.checks),
        warnings=len(record.warnings),
        error=record.error,
        finished=record.completed_at is not None,
        cancelled=record.cancelled,
    )


def _draft_diffs(
    root: Path,
    catalogs: dict[CatalogName, Catalog],
    runs: list[tuple[Path, RunRecord]],
    problems: list[str],
) -> list[DraftDiff]:
    """Every approved entry of either method that has a first pass on disk."""
    found: list[tuple[str, Method, Path, TraitEntry]] = []
    for method in METHODS:
        for trait_id, approved in catalogs[method].traits.items():
            path = _first_pass(root, method, approved, runs)
            if path is not None:
                found.append((trait_id, method, path, approved))
    diffs: list[DraftDiff] = []
    for trait_id, method, path, approved in sorted(found, key=lambda x: x[:2]):
        try:
            draft = read_entry(path)
        except (OSError, ValueError) as error:
            problems.append(f"{_relative(path, root)}: {_describe(error)}")
            continue
        diffs.append(
            DraftDiff(
                trait_id=trait_id,
                method=method,
                first_pass=_relative(path, root),
                diff=diff_entries(draft, approved),
            )
        )
    return diffs


def _first_pass(
    root: Path,
    method: Method,
    approved: TraitEntry,
    runs: list[tuple[Path, RunRecord]],
) -> Path | None:
    """A manual entry's first pass is the copy in thesis/first-pass/manual.
    A pipeline entry's is its preserved first-pass snapshot, else the draft of
    the run the entry names, else the newest run of the trait, else the working
    draft in curation/drafts. Legacy artifact locations remain readable."""
    if method == "manual":
        copy = thesis_path(root, "first-pass", "manual", f"{approved.id}.json")
        return copy if copy.is_file() else None
    snapshot = thesis_path(root, "first-pass", "pipeline", f"{approved.id}.json")
    if snapshot.is_file():
        return snapshot
    candidates = [
        run_dir / "draft.json"
        for run_dir, record in runs
        if record.trait_id == approved.id
    ]
    named = [p for p in candidates if p.parent.name == approved.provenance.run_id]
    working = draft_path(root / "curation" / "drafts", approved.id, "pipeline")
    for path in [*named, *reversed(candidates), working]:
        if path.is_file():
            return path
    return None


def _agreement(
    root: Path, catalogs: dict[CatalogName, Catalog], problems: list[str]
) -> list[Agreement]:
    manual, pipeline = catalogs["manual"].traits, catalogs["pipeline"].traits
    shared = sorted(set(manual) & set(pipeline))
    rows: list[Agreement] = []
    if not shared:
        return rows
    for path in sorted(p for p in root.glob(FIXTURES) if p.is_file()):
        try:
            upload = read_upload(decode_upload(path.read_bytes()))
        except (OSError, ValueError) as error:
            problems.append(f"{_relative(path, root)}: {error}")
            continue
        for trait_id in shared:
            first = evaluate(manual[trait_id], upload)
            second = evaluate(pipeline[trait_id], upload)
            reading = (_result(first), _primary(first))
            agree = reading == (_result(second), _primary(second))
            rows.append(
                Agreement(
                    fixture=_relative(path, root),
                    trait_id=trait_id,
                    manual_outcome=first.outcome,
                    pipeline_outcome=second.outcome,
                    manual_result=_result(first),
                    pipeline_result=_result(second),
                    manual_primary=_primary(first),
                    pipeline_primary=_primary(second),
                    agree=agree,
                    manual_markers={} if agree else _statuses(first),
                    pipeline_markers={} if agree else _statuses(second),
                )
            )
    return rows


def _result(metrics: TraitAnalysisMetrics) -> str:
    """What the outcome means to a reader, independent of its key."""
    if metrics.outcome in (UNAVAILABLE, EDUCATIONAL):
        return metrics.outcome
    return metrics.tone


def _primary(metrics: TraitAnalysisMetrics) -> str:
    """The primary marker as the entry read it from the file."""
    primary = [item for item in metrics.markers if item.role == "primary"]
    return ", ".join(
        f"{item.rsid} {_status(item.status, item.genotype)}" for item in primary
    )


def _status(status: str, genotype: str | None) -> str:
    return status + (f" {genotype}" if genotype else "")


def _statuses(metrics: TraitAnalysisMetrics) -> dict[str, str]:
    return {item.rsid: _status(item.status, item.genotype) for item in metrics.markers}


# --- markdown ------------------------------------------------------------------


def render_markdown(report: Report) -> str:
    """One table per measure; an empty table is a header with no rows."""
    lines = ["# Thesis experiment report", ""]
    lines += _table(
        "Active minutes per trait and method",
        ["trait", "method", *PHASES, "total"],
        [
            [item.trait_id, item.method]
            + [_number(item.minutes[phase]) for phase in PHASES]
            + [_number(item.total)]
            for item in report.effort
        ],
    )
    lines += _table(
        "Active minutes per method",
        ["method", "traits", *PHASES, "total"],
        [
            [item.method, str(item.traits)]
            + [_number(item.minutes[phase]) for phase in PHASES]
            + [_number(item.total)]
            for item in report.effort_totals
        ],
    )
    lines += _table(
        "Readability (1 to 5, mean per trait and method)",
        ["trait", "method", "ratings", "mean score", "all rated blind"],
        [
            [
                item.trait_id,
                item.method,
                str(item.ratings),
                _number(item.mean_score),
                _yes(item.all_blind),
            ]
            for item in report.readability
        ],
    )
    lines += _table(
        "Pipeline runs",
        [
            "run",
            "trait",
            "drafter",
            "seconds",
            "check errors",
            "check warnings",
            "run warnings",
            "failed",
        ],
        [
            [
                run.run_id,
                run.trait_id,
                run.drafter or "none",
                _number(run.seconds),
                str(run.check_errors),
                str(run.check_warnings),
                str(run.warnings),
                (
                    "cancelled"
                    if run.cancelled
                    else _yes(run.error is not None) if run.finished else "unfinished"
                ),
            ]
            for run in report.runs
        ],
    )
    lines += _table(
        "First pass versus approved entry (slots by path)",
        [
            "trait",
            "method",
            "first pass",
            "texts changed",
            "texts added",
            "texts removed",
            "texts unchanged",
            "facts changed",
            "facts added",
            "facts removed",
            "facts unchanged",
            "findings rejected",
            "findings added",
            "citations accurate",
            "citations corrected",
            "paragraphs citing a finding",
            "alleles",
            "outcomes changed",
        ],
        [_diff_row(item) for item in report.diffs],
    )
    lines += _table(
        "Outcome agreement on the DNA fixtures (by result and primary reading)",
        [
            "fixture",
            "trait",
            "manual outcome",
            "pipeline outcome",
            "manual result",
            "pipeline result",
            "manual primary",
            "pipeline primary",
            "agree",
            "marker statuses",
        ],
        [
            [
                row.fixture,
                row.trait_id,
                row.manual_outcome,
                row.pipeline_outcome,
                row.manual_result,
                row.pipeline_result,
                row.manual_primary,
                row.pipeline_primary,
                _yes(row.agree),
                _disagreement(row),
            ]
            for row in report.agreement
        ],
    )
    if report.problems:
        lines += [
            "## Problems",
            "",
            *(f"- {problem}" for problem in report.problems),
            "",
        ]
    return "\n".join(lines)


def _diff_row(item: DraftDiff) -> list[str]:
    diff = item.diff
    return [
        item.trait_id,
        item.method,
        item.first_pass,
        *(
            str(value)
            for counts in (diff.texts, diff.facts)
            for value in (
                counts.changed,
                counts.added,
                counts.removed,
                counts.unchanged,
            )
        ),
        _listing(diff.findings_rejected),
        _listing(diff.findings_added),
        citation_accuracy(diff),
        _listing(diff.citations.corrected),
        paragraphs_cited(diff),
        "; ".join(allele_check(check) for check in diff.alleles),
        _listing(diff.outcomes_changed),
    ]


def citation_accuracy(diff: DiffResult) -> str:
    """First-pass findings kept with source, locator and quote unchanged."""
    citations = diff.citations
    accuracy = citations.accuracy
    share = "" if accuracy is None else f" ({_number(accuracy * 100)}%)"
    return f"{citations.accurate} of {citations.findings}{share}"


def paragraphs_cited(diff: DiffResult) -> str:
    citations = diff.citations
    return (
        f"{citations.cited_first_pass} of {citations.paragraphs_first_pass} -> "
        f"{citations.cited_approved} of {citations.paragraphs_approved}"
    )


def allele_check(check: AlleleCheck) -> str:
    if check.verdict in ("added", "removed"):
        return f"{check.rsid} {check.verdict}"
    if check.verdict == "unchanged":
        effect = f", effect {check.effect_after}" if check.effect_after else ""
        return f"{check.rsid} unchanged ({check.studied_after}{effect})"
    return (
        f"{check.rsid} {check.verdict}: studied {check.studied_before} -> "
        f"{check.studied_after}, effect {check.effect_before or 'none'} -> "
        f"{check.effect_after or 'none'}"
    )


def _disagreement(row: Agreement) -> str:
    if row.agree:
        return ""
    return (
        f"manual: {_markers(row.manual_markers)}; "
        f"pipeline: {_markers(row.pipeline_markers)}"
    )


def _markers(statuses: dict[str, str]) -> str:
    return ", ".join(f"{rsid} {status}" for rsid, status in statuses.items())


def _table(title: str, header: list[str], rows: list[list[str]]) -> list[str]:
    lines = [f"## {title}", "", _row(header), _row(["---"] * len(header))]
    lines += [_row(row) for row in rows]
    return [*lines, ""]


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def _listing(items: list[str]) -> str:
    return f"{len(items)} ({', '.join(items)})" if items else "0"
