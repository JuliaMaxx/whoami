"""Replay a saved run offline and check that its non-model steps are deterministic.

Contract::

    replay(run_dir, *, work_dir=None) -> ReplayResult

- ``inputs.json`` in the run folder lists every saved response (Europe PMC,
  GWAS Catalog, RefSNP and the background of a model draft) with its URL,
  file and SHA-256. Each file is hashed
  again first; a missing file or a different hash raises ``ReplayError`` and
  nothing is replayed.
- The saved bodies are then served by URL to ``run.research`` with the model
  off, an empty RefSNP cache and a scratch runs and drafts folder (a temporary
  folder unless ``work_dir`` is given): acquisition, resolution, structured
  findings, the template drafter and the checks run again.
- The replayed draft is compared with the run's ``draft.json``, ignoring the
  run id and the drafting time. A run whose draft used the model (model
  findings or the model drafter) is verified and replayed but not comparable:
  the model is never called again.

``resume(run_dir, ...)`` runs the trait again from the same saved responses
(offline, verified the same way) with the model on and the model reply cache:
every model call the earlier run finished is answered from the cache, so only
the calls it never finished are made. The seed is the run's own, with the
curator-declared ``phenotype_terms``, ``allele_aliases`` and ``effect`` of the
current ``seeds.json`` entry, so an effect declared after a run takes effect
on resume without a single new request."""

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from pydantic import Field, ValidationError

from .llm import LLMClient
from .run import (
    CACHE_DIR,
    DRAFTS_DIR,
    GENERATOR,
    INPUTS_FILE,
    LLM_CACHE_DIR,
    PROMPTS_DIR,
    RUNS_DIR,
    KeepRun,
    research,
)
from .seeds import SEEDS_PATH, load_seeds
from .types import ResearchModel, RunInputs, RunRecord, Seed

IGNORED = {("provenance", "run_id"), ("provenance", "drafted_at")}
MAX_DIFFERENCES = 20


class ReplayError(RuntimeError):
    """The run folder cannot be replayed: missing files or a changed response."""


class ReplayResult(ResearchModel):
    run_id: str
    replay_run_id: str | None = None
    verified_responses: int = 0
    comparable: bool = False
    identical: bool | None = None
    differences: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    error: str | None = None


class ReplayFetch:
    """Serves the saved bodies by URL; a URL the run never fetched is an error."""

    def __init__(self, answers: dict[str, tuple[int, bytes] | str]) -> None:
        self.answers = answers
        self.missing: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        answer = self.answers.get(url)
        if answer is None:
            self.missing.append(url)
            raise OSError(f"{url}: not fetched by the original run")
        if isinstance(answer, str):
            raise OSError(answer)  # the original request failed the same way
        return answer


def load(run_dir: Path) -> tuple[RunRecord, RunInputs]:
    try:
        record = RunRecord.model_validate_json(
            (run_dir / "run.json").read_text(encoding="utf-8")
        )
        inputs = RunInputs.model_validate_json(
            (run_dir / INPUTS_FILE).read_text(encoding="utf-8")
        )
    except (OSError, ValidationError) as error:
        raise ReplayError(
            f"{run_dir}: run.json and {INPUTS_FILE} are needed for a replay ({error})"
        ) from error
    return record, inputs


def verified_answers(
    run_dir: Path, inputs: RunInputs
) -> dict[str, tuple[int, bytes] | str]:
    """Every saved body by URL, after checking its SHA-256 against the record."""
    answers: dict[str, tuple[int, bytes] | str] = {}
    for response in inputs.responses:
        if response.path is None or response.sha256 is None:
            answers.setdefault(response.url, response.error or "request failed")
            continue
        try:
            body = (run_dir / response.path).read_bytes()
        except OSError as error:
            raise ReplayError(f"response {response.id}: {error}") from error
        digest = hashlib.sha256(body).hexdigest()
        if digest != response.sha256:
            raise ReplayError(
                f"response {response.id} ({response.path}) was changed: SHA-256 "
                f"{digest} differs from the recorded {response.sha256}"
            )
        answers.setdefault(response.url, (response.status or 200, body))
    return answers


def replay(
    run_dir: Path,
    *,
    work_dir: Path | None = None,
    prompts_dir: Path = PROMPTS_DIR,
    seeds_path: Path = SEEDS_PATH,
) -> ReplayResult:
    record, inputs = load(run_dir)
    answers = verified_answers(run_dir, inputs)
    result = ReplayResult(run_id=record.run_id, verified_responses=len(answers))
    seed = inputs.seed
    if seed.effect is not None and seed.effect.results is None:
        # A run from before the results existed: drafting needs them.
        seed = current_interpretation(seed, seeds_path)
        result.notes.append(
            "the run's effect has no results; the effect of the current seeds "
            "file is used"
        )
    model_steps = {"llm_findings", "draft_llm"}
    used_model = record.drafter == "llm" or any(
        step.name in model_steps and step.status == "ok" for step in record.steps
    )
    unfinished = record.completed_at is None
    result.comparable = not used_model and not unfinished
    if unfinished:
        result.notes.append(
            "the run did not finish (stopped while drafting): its saved responses "
            "are verified and replayed, but it has no draft to compare"
        )
    elif used_model:
        result.notes.append(
            "the original draft used the model; the replay runs without it, so the "
            "drafts are not compared"
        )
    old_generator = _generator(run_dir / "draft.json")
    if old_generator and old_generator != GENERATOR:
        result.notes.append(
            f"the run was drafted by {old_generator} and is replayed by {GENERATOR}; "
            "differences may come from the newer code, not from changed inputs"
        )
    with tempfile.TemporaryDirectory(prefix="whoami-replay-") as temp:
        base = work_dir or Path(temp)
        fetch = ReplayFetch(answers)
        replayed = research(
            record.trait_name,
            seed=seed,
            limit=inputs.limit,
            runs_dir=base / "runs",
            drafts_dir=base / "drafts",
            cache_dir=base / "cache",
            prompts_dir=prompts_dir,
            fetch=fetch,
            use_llm=False,
            overwrite=True,
            now=lambda: record.started_at,
        )
        result.replay_run_id = replayed.run_id
        result.error = replayed.error
        result.notes.extend(f"not in the saved run: {url}" for url in fetch.missing)
        new_draft = base / "runs" / replayed.run_id / "draft.json"
        old_draft = run_dir / "draft.json"
        if not result.comparable:
            return result
        if not old_draft.is_file() or not new_draft.is_file():
            result.identical = old_draft.is_file() == new_draft.is_file()
            if not result.identical:
                result.differences.append(
                    "draft.json: written by only one of the two runs"
                )
            return result
        result.differences = differences(_read(old_draft), _read(new_draft))
        result.identical = not result.differences and not fetch.missing
    return result


def resume(
    run_dir: Path,
    *,
    llm: LLMClient | None = None,
    llm_cache_dir: Path | None = LLM_CACHE_DIR,
    seeds_path: Path = SEEDS_PATH,
    runs_dir: Path = RUNS_DIR,
    drafts_dir: Path = DRAFTS_DIR,
    cache_dir: Path = CACHE_DIR,
    prompts_dir: Path = PROMPTS_DIR,
    overwrite: bool = False,
    deadline_seconds: float | None = None,
    keep: KeepRun = "all",
) -> RunRecord:
    """A new run of the same trait from ``run_dir``'s saved responses, with the
    model and its reply cache; see the module text. ``keep`` as in research()."""
    record, inputs = load(run_dir)
    fetch = ReplayFetch(verified_answers(run_dir, inputs))
    return research(
        record.trait_name,
        seed=current_interpretation(inputs.seed, seeds_path),
        limit=inputs.limit,
        runs_dir=runs_dir,
        drafts_dir=drafts_dir,
        cache_dir=cache_dir,
        prompts_dir=prompts_dir,
        fetch=fetch,
        llm=llm,
        use_llm=True,
        overwrite=overwrite,
        deadline_seconds=deadline_seconds,
        llm_cache_dir=llm_cache_dir,
        # A redraft of a redraft still names the run that searched.
        source_run=record.source_run or record.run_id,
        keep=keep,
    )


def current_interpretation(seed: Seed, seeds_path: Path) -> Seed:
    """The run's seed with the phenotype terms, allele aliases and effect the
    curator has declared since; nothing that changes a request is taken over.

    The effect is built with ``model_copy``, so the seed validator does not
    add its marker or paper: a marker or paper the run never fetched stays
    out (its checks report it) instead of asking for a request the saved run
    cannot answer."""
    current = next(
        (s for s in load_seeds(seeds_path) if s.trait_id == seed.trait_id), None
    )
    if current is None:
        return seed
    return seed.model_copy(
        update={
            "phenotype_terms": current.phenotype_terms,
            "allele_aliases": current.allele_aliases,
            "effect": current.effect,
        }
    )


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def differences(old: Any, new: Any, path: tuple[str, ...] = ()) -> list[str]:
    """Paths where the two drafts differ, run id and drafting time excepted."""
    if path in IGNORED:
        return []
    where = ".".join(path) or "draft"
    if isinstance(old, dict) and isinstance(new, dict):
        found: list[str] = []
        for key in dict.fromkeys([*old, *new]):
            if key not in old or key not in new:
                found.append(f"{where}.{key}: present in only one draft")
            else:
                found.extend(differences(old[key], new[key], (*path, str(key))))
        return found[:MAX_DIFFERENCES]
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        found = []
        for index, (first, second) in enumerate(zip(old, new)):
            found.extend(differences(first, second, (*path, str(index))))
        return found[:MAX_DIFFERENCES]
    if old != new:
        return [f"{where}: {json.dumps(old)[:80]} != {json.dumps(new)[:80]}"]
    return []


def _generator(draft_path: Path) -> str | None:
    """The generator that wrote a saved draft, if it can be read."""
    try:
        provenance = _read(draft_path).get("provenance") or {}
    except (OSError, ValueError, AttributeError):
        return None
    generator = provenance.get("generator") if isinstance(provenance, dict) else None
    return generator if isinstance(generator, str) else None
