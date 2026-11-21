"""The model comparison: blind rating sheets and one table of every measure.

Contract used by ``__main__.py``::

    write_blind(root, trait_id, force=False) -> (sheet path, key path)
    comparison_rows(root) -> (rows, problems)
    render_comparison(rows, problems) -> markdown

- **Versions.** For each trait, the newest measured run of each model that
  wrote a draft. A run is filed under the model it called (``run.json``
  ``llm.model``), also when that model failed and the template wrote the
  text (``model_failed``); ``template`` is a run with no model. A run whose
  model calls were all answered from the reply cache measured nothing new
  and is left out.
- **Blind sheet.** ``curation/blind/<trait_id>/versions.md`` shows those
  drafts, and the hand-written entry when the trait has one, as "Version A,
  B, C..." in a random order. The key is kept apart, in
  ``curation/blind/keys/<trait_id>.json``. A rater fills
  ``curation/model-ratings.csv`` by version letter without opening the key.
  A key is never replaced while the ratings file has rows for its trait, and
  otherwise only with ``force``.
- **Table.** Once a trait has a key, its rows are the key's versions (the
  rated runs, even if newer runs exist); before that, the newest versions.
  Each row has the automatic measures from ``run.json`` (``metrics`` and
  ``tally``; for the hand-written entry, its own text measures) and the
  means of the human ratings of that version. ``models_summary`` averages
  each measure of a model over the traits that have it."""

import csv
import json
import random
from pathlib import Path
from statistics import mean
from typing import Any

from pydantic import Field, ValidationError

from backend.models.trait import TraitEntry
from backend.services.catalog import read_entry
from backend.services.research.metrics import measure
from backend.services.research.run import INPUTS_FILE
from backend.services.research.types import RunRecord

from .diff import ExperimentModel

HAND_WRITTEN = "hand-written"
COPIES = {"no_copies": "no copy", "one_copy": "one copy", "two_copies": "two copies"}
RATING_COLUMNS = (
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
)
# Run warnings of a background request that failed (``background.py``, and
# the step itself in ``run.py``): the model then read a thinner input.
BACKGROUND_FAILURES = (
    "NCBI Gene summary of",
    "Wikipedia text for",
    "background failed",
)
# What a redraft takes from the current seeds file (``replay.resume``): the
# seed fields that change what the model reads, with their names in Problems.
CURATOR_INPUTS = {
    "effect": "declared effect",
    "phenotype_terms": "phenotype terms",
    "allele_aliases": "allele names",
}
# The automatic measures shown, in this order, with their column titles.
MEASURES = {
    "model_seconds": "model s",
    "tokens_per_second": "tok/s",
    "tokens_written": "tokens out",
    "gpu_share": "on GPU",
    "model_failed": "failed",
    "sections": "sections",
    "words_sections": "words",
    "words_per_section": "words/section",
    "floors_met": "floors met",
    "slots_template": "template slots",
    "sections_left_out": "left out",
    "rewrite_kept": "rewritten",
    "flesch_reading_ease": "Flesch",
    "fk_grade": "grade",
    "jargon_per_100": "jargon/100",
    "everyday_per_100": "everyday/100",
    "copied_share": "copied",
    "benchmark_words": "words vs hand-written",
}
RATINGS = {
    "factual_errors": "errors",
    "interest_1_to_5": "interest",
    "clarity_1_to_5": "clarity",
    "everyday_1_to_5": "everyday",
    "publishable": "publishable",
    "minutes_to_fix": "fix min",
}


class Rating(ExperimentModel):
    trait_id: str = Field(min_length=1)
    version: str = Field(pattern=r"^[A-Z]$")
    rater: str = ""
    factual_errors: int = Field(ge=0)
    error_notes: str = ""
    interest_1_to_5: int = Field(ge=1, le=5)
    clarity_1_to_5: int = Field(ge=1, le=5)
    everyday_1_to_5: int = Field(ge=1, le=5)
    publishable: bool
    minutes_to_fix: float = Field(ge=0)
    date: str = ""


class Version(ExperimentModel):
    model: str  # a model name, "template" or "hand-written"
    run_id: str | None = None


class ComparisonRow(ExperimentModel):
    trait_id: str
    version: str  # the blind letter, "" before a sheet exists
    model: str
    run_id: str | None
    measures: dict[str, float] = Field(default_factory=dict)
    ratings: dict[str, float] = Field(default_factory=dict)
    raters: int = 0  # different raters of this version


# -- versions -------------------------------------------------------------------


def saved_runs(root: Path) -> list[tuple[RunRecord, Path]]:
    """Every readable, measured run that wrote a draft, with its folder.
    Runs from before the measures existed, and runs whose model calls all
    came from the reply cache, are left out."""
    found = []
    for path in sorted((root / "curation" / "runs").glob("*/run.json")):
        try:
            record = RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # a run from an older version of the pipeline
        calls = record.llm.exchanges if record.llm else []
        if calls and all(call.cached for call in calls):
            continue
        if record.metrics and (path.parent / "draft.json").is_file():
            found.append((record, path.parent))
    return found


def model_of(record: RunRecord) -> str:
    return record.llm.model if record.llm else "template"


def newest_drafts(root: Path, trait_id: str) -> dict[str, tuple[RunRecord, Path]]:
    """Per model, its newest run of the trait."""
    found: dict[str, tuple[RunRecord, Path]] = {}
    for record, folder in saved_runs(root):
        if record.trait_id != trait_id:
            continue
        known = found.get(model_of(record))
        if known is None or record.started_at > known[0].started_at:
            found[model_of(record)] = (record, folder)
    return found


def hand_written(root: Path, trait_id: str) -> TraitEntry | None:
    path = root / "data" / "catalog" / "manual" / f"{trait_id}.json"
    return read_entry(path) if path.is_file() else None


# -- the blind sheet ------------------------------------------------------------


def key_path(root: Path, trait_id: str) -> Path:
    return root / "curation" / "blind" / "keys" / f"{trait_id}.json"


def write_blind(root: Path, trait_id: str, force: bool = False) -> tuple[Path, Path]:
    key_file = key_path(root, trait_id)
    if key_file.is_file():
        rated = [
            r for r in read_ratings(ratings_path(root), []) if r.trait_id == trait_id
        ]
        if rated:
            raise FileExistsError(
                f"{key_file} is in use: model-ratings.csv rates {len(rated)} "
                f"version(s) of {trait_id} by its letters"
            )
        if not force:
            raise FileExistsError(f"{key_file} exists (pass --force to redo it)")
    entries: list[tuple[Version, TraitEntry]] = []
    for model, (record, run_dir) in sorted(newest_drafts(root, trait_id).items()):
        entry = read_entry(run_dir / "draft.json")
        entries.append((Version(model=model, run_id=record.run_id), entry))
    if not entries:
        raise ValueError(f"no measured drafts of {trait_id} to compare yet")
    manual = hand_written(root, trait_id)
    if manual is not None:
        entries.append((Version(model=HAND_WRITTEN), manual))
    seed = random.SystemRandom().randrange(1_000_000)
    random.Random(seed).shuffle(entries)  # the seed makes the order repeatable
    letters = [chr(ord("A") + index) for index in range(len(entries))]
    lines = [
        f"# {entries[0][1].name}: versions to rate",
        "",
        "Rate every version in `curation/model-ratings.csv`, one row per version,",
        "before opening the key. Count factual errors against the papers.",
        "",
    ]
    for letter, (_, entry) in zip(letters, entries):
        lines += [f"## Version {letter}", "", *entry_text(entry), ""]
    sheet = root / "curation" / "blind" / trait_id / "versions.md"
    sheet.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    key = {
        "trait_id": trait_id,
        "seed": seed,
        "versions": {
            letter: version.model_dump()
            for letter, (version, _) in zip(letters, entries)
        },
    }
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_text(
        json.dumps(key, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return sheet, key_file


def entry_text(entry: TraitEntry) -> list[str]:
    """What a reader sees of an entry, as plain markdown."""
    texts = entry.texts
    lines = [
        f"**Description.** {texts.description}",
        "",
        f"**Simple summary.** {texts.simple_summary}",
        "",
        f"**Technical summary.** {texts.technical_summary}",
        "",
    ]
    outcomes = getattr(entry.interpretation, "outcomes", {})
    for key, outcome in outcomes.items():
        if key in COPIES:
            lines += [
                f"**Result with {COPIES[key]} ({outcome.label}).** {outcome.headline} "
                f"{outcome.headline_tooltip} {outcome.outcome_summary}",
                "",
            ]
    layers = {
        "Simple": texts.layers.simple,
        "Genetic": texts.layers.genetic,
        "Technical": texts.layers.technical,
        "Practical takeaway": texts.practical_takeaway,
        "Research spotlight": texts.research_spotlight,
    }
    for layer, sections in layers.items():
        lines += [f"### {layer}", ""]
        for section in sections:
            title = section.title
            if not title.endswith((".", "?", "!", ":")):
                title += "."
            lines += [f"**{title}** {section.body}", ""]
    return lines


# -- the table ------------------------------------------------------------------


def ratings_path(root: Path) -> Path:
    return root / "curation" / "model-ratings.csv"


def read_ratings(path: Path, problems: list[str]) -> list[Rating]:
    if not path.is_file():
        return []
    ratings = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for number, raw in enumerate(csv.DictReader(handle), start=2):
            values = {name: (raw.get(name) or "").strip() for name in RATING_COLUMNS}
            if not any(values.values()):
                continue
            values["version"] = values["version"].upper()
            try:
                ratings.append(Rating.model_validate(values))
            except ValidationError as error:
                first = error.errors()[0]
                where = ".".join(str(part) for part in first["loc"])
                problems.append(f"{path.name} line {number}: {where}: {first['msg']}")
    return ratings


def comparison_rows(root: Path) -> tuple[list[ComparisonRow], list[str]]:
    problems: list[str] = []
    ratings = read_ratings(ratings_path(root), problems)
    saved = saved_runs(root)
    runs = {record.run_id: record for record, _ in saved}
    folders = {record.run_id: folder for record, folder in saved}
    cached = cached_only_runs(root)
    # A trait whose every run came from the reply cache is listed too, so
    # its Problems say why it has no rows.
    traits = sorted({r.trait_id for r in [*runs.values(), *cached]})
    rows: list[ComparisonRow] = []
    for trait_id in traits:
        keyed = _blind_key(root, trait_id, problems)
        if keyed:  # the rated versions, as the key lists them
            versions = list(keyed.items())
        else:
            versions = [
                ("", Version(model=model, run_id=record.run_id))
                for model, (record, _) in sorted(newest_drafts(root, trait_id).items())
            ]
        for letter, version in versions:
            row = ComparisonRow(
                trait_id=trait_id,
                version=letter,
                model=version.model,
                run_id=version.run_id,
                measures=_measures(root, trait_id, version, runs, problems),
            )
            rows.append(_rated(row, ratings))
        problems.extend(
            input_problems(
                trait_id,
                [runs[v.run_id] for _, v in versions if v.run_id in runs],
                folders,
            )
        )
        shown = {version.model for _, version in versions}
        for record in [] if keyed else cached:  # a key fixes the versions
            if record.trait_id == trait_id and model_of(record) not in shown:
                problems.append(
                    f"{trait_id}: {model_of(record)} has no measured version: its "
                    f"run {record.run_id} was answered wholly from the reply cache "
                    "(move curation/cache/llm aside and redraft it)"
                )
        known = {letter for letter, _ in versions if letter}
        for rating in ratings:
            if rating.trait_id == trait_id and rating.version not in known:
                problems.append(
                    f"a rating of {trait_id} version {rating.version}: no such "
                    "version in its key"
                )
    return rows, problems


def input_problems(
    trait_id: str, records: list[RunRecord], folders: dict[str, Path]
) -> list[str]:
    """Why the compared runs of a trait may not have read the same input:
    another research run (``source_run``), or another curator input that a
    redraft takes from the current seeds file (the declared effect, the
    phenotype terms, the allele names), among every run; another prompt
    version, among the model drafts; a model draft without the gene and
    Wikipedia background. The hand-written entry has no run and is not
    checked. One line per difference, for "Problems", with the models that
    share each value."""
    found: list[str] = []
    runs = {record.run_id: record for record in records}

    def differ(what: str, values: dict[str, str], *, show: bool = True) -> None:
        groups: dict[str, list[str]] = {}
        for run_id, value in values.items():
            groups.setdefault(value, []).append(run_id)
        if len(groups) > 1:
            # Without the value (a whole effect), one run of each group says
            # which inputs.json to open.
            parts = [
                ", ".join(model_of(runs[i]) for i in ids)
                + (f": {value}" if show else f" (e.g. {ids[0]})")
                for value, ids in groups.items()
            ]
            found.append(
                f"{trait_id}: the versions differ in {what} ({' vs '.join(parts)})"
            )

    differ("research run", {r.run_id: r.source_run or r.run_id for r in records})
    seeds: dict[str, dict[str, Any]] = {}
    for record in records:
        seed = _seed_of(folders.get(record.run_id))
        if seed is None:
            found.append(
                f"{trait_id}: {model_of(record)} ({record.run_id}) has no readable "
                f"{INPUTS_FILE}, so its input cannot be compared"
            )
        else:
            seeds[record.run_id] = seed
    for field, what in CURATOR_INPUTS.items():
        differ(
            what,
            {
                # A missing field (an older run) is the same as an empty one.
                i: json.dumps(seed.get(field) or None, sort_keys=True)
                for i, seed in seeds.items()
            },
            show=False,
        )
    drafted = [r for r in records if r.drafter == "llm" and r.llm is not None]
    differ(
        "prompt version",
        {
            r.run_id: r.llm.prompt_version or "no prompt version"
            for r in drafted
            if r.llm
        },
    )
    for record in drafted:
        background = record.background
        failed = [w for w in record.warnings if w.startswith(BACKGROUND_FAILURES)]
        if background is None or not (background.genes or background.everyday):
            found.append(
                f"{trait_id}: {model_of(record)} ({record.run_id}) was drafted "
                "without the gene and Wikipedia background"
            )
        elif failed:  # one part is missing: NCBI or Wikipedia did not answer
            found.append(
                f"{trait_id}: {model_of(record)} ({record.run_id}) was drafted "
                f"with part of the background only: {_failure(failed[0])}"
            )
    return found


def _failure(warning: str) -> str:
    """ "Wikipedia text for 'X' failed: <url>: not fetched by the original
    run" as "Wikipedia text for 'X' failed: not fetched by the original run":
    what failed and why, without the URL between them."""
    head, _, rest = warning.partition(" failed: ")
    return f"{head} failed: {rest.rsplit(': ', 1)[-1][:100]}"


def _seed_of(folder: Path | None) -> dict[str, Any] | None:
    """The seed a run used, as saved in its ``inputs.json`` (read as plain
    JSON, so a seed field renamed later does not make old runs unreadable)."""
    if folder is None:
        return None
    try:
        seed = json.loads((folder / INPUTS_FILE).read_text(encoding="utf-8"))["seed"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return seed if isinstance(seed, dict) else None


def cached_only_runs(root: Path) -> list[RunRecord]:
    """Runs with a draft whose model calls were all answered from the reply
    cache: they measured nothing, so ``saved_runs`` leaves them out."""
    found = []
    for path in sorted((root / "curation" / "runs").glob("*/run.json")):
        try:
            record = RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        calls = record.llm.exchanges if record.llm else []
        if calls and all(call.cached for call in calls):
            if (path.parent / "draft.json").is_file():
                found.append(record)
    return found


def _measures(
    root: Path,
    trait_id: str,
    version: Version,
    runs: dict[str, RunRecord],
    problems: list[str],
) -> dict[str, float]:
    if version.model == HAND_WRITTEN:
        manual = hand_written(root, trait_id)
        found = measure(manual, None, "", manual) if manual else {}
    elif version.run_id in runs:
        record = runs[version.run_id]
        found = {**record.tally, **record.metrics}
    else:
        problems.append(
            f"{trait_id}: run {version.run_id} of the key is not among the measured "
            "runs (deleted, unmeasured, or answered wholly from the reply cache)"
        )
        found = {}
    return {
        name: float(value)
        for name, value in found.items()
        if name in MEASURES and isinstance(value, (int, float))
    }


def _blind_key(root: Path, trait_id: str, problems: list[str]) -> dict[str, Version]:
    path = key_path(root, trait_id)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            letter: Version.model_validate(value)
            for letter, value in data["versions"].items()
        }
    except (OSError, ValueError, KeyError) as error:
        problems.append(f"{path}: {error}")
        return {}


def _rated(row: ComparisonRow, ratings: list[Rating]) -> ComparisonRow:
    """The row with the means of its version's ratings, if it has any."""
    mine = [
        r for r in ratings if r.trait_id == row.trait_id and r.version == row.version
    ]
    if not row.version or not mine:
        return row
    means = {
        name: round(mean(float(getattr(rating, name)) for rating in mine), 2)
        for name in RATINGS
    }
    raters = len({rating.rater or f"line {i}" for i, rating in enumerate(mine)})
    return row.model_copy(update={"ratings": means, "raters": raters})


def models_summary(rows: list[ComparisonRow]) -> list[ComparisonRow]:
    """Per model, each measure and rating averaged over the traits that have
    it; ``raters`` is the most raters any one trait had."""
    summary = []
    for model in sorted({row.model for row in rows}):
        mine = [row for row in rows if row.model == model]
        summary.append(
            ComparisonRow(
                trait_id=f"{len(mine)} trait{'s' if len(mine) > 1 else ''}",
                version="",
                model=model,
                run_id=None,
                measures=_means([row.measures for row in mine]),
                ratings=_means([row.ratings for row in mine]),
                raters=max(row.raters for row in mine),
            )
        )
    return summary


def _means(values: list[dict[str, float]]) -> dict[str, float]:
    names = {name for found in values for name in found}
    return {
        name: round(mean(found[name] for found in values if name in found), 2)
        for name in names
    }


def render_comparison(rows: list[ComparisonRow], problems: list[str]) -> str:
    header = [
        "trait",
        "version",
        "model",
        *MEASURES.values(),
        *RATINGS.values(),
        "raters",
    ]
    lines = [
        "# Model comparison",
        "",
        'Means are over the traits that have the measure ("words vs '
        'hand-written" only exists for traits with a hand-written entry).',
        "",
    ]
    for title, table in (
        ("Per model (mean over traits)", models_summary(rows)),
        ("Per trait", rows),
    ):
        lines += [f"## {title}", "", _row(header), _row(["---"] * len(header))]
        lines += [_row(_cells(row)) for row in table]
        lines.append("")
    if problems:
        lines += ["## Problems", "", *(f"- {problem}" for problem in problems), ""]
    return "\n".join(lines)


def write_csv(rows: list[ComparisonRow], path: Path) -> None:
    header = ["trait_id", "version", "model", "run_id", *MEASURES, *RATINGS, "raters"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow(
                [
                    row.trait_id,
                    row.version,
                    row.model,
                    row.run_id or "",
                    *(row.measures.get(name, "") for name in MEASURES),
                    *(row.ratings.get(name, "") for name in RATINGS),
                    row.raters,
                ]
            )


def _cells(row: ComparisonRow) -> list[str]:
    def shown(found: dict[str, float], name: str) -> str:
        return f"{found[name]:g}" if name in found else ""

    return [
        row.trait_id,
        row.version,
        row.model,
        *(shown(row.measures, name) for name in MEASURES),
        *(shown(row.ratings, name) for name in RATINGS),
        str(row.raters),
    ]


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"
