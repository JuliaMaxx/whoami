"""The orchestrator: ``research("Lactose digestion ability")`` -> a draft entry.

Every step is timed and recorded in ``curation/runs/<run_id>/run.json``;
failures are recorded there, never hidden. The model drafter is used when an
endpoint answers, otherwise the template drafter; the draft always validates.

``inputs.json`` next to it keeps the seed, the limit and every saved response
(acquisition, RefSNP and, for a model draft, the NCBI Gene and Wikipedia
background) with its URL and SHA-256: the input of ``replay``.

A run has no deadline by default: a slow local model is slow, not broken, and
the client's idle timeout catches a silent one. ``deadline_seconds`` (the
CLI's ``--deadline``) still skips model steps once a run is older. With
``llm_cache_dir`` every model reply is kept under the hash of its request, so
a re-run or ``resume`` repeats no finished model call.

``RUNNING`` lists the runs going on in this process, with their record as it
grows, so the curator page can follow them. A run is cancelled through its
``cancel`` event: it is checked before every step, before every request and
on every streamed line of a model reply. A cancelled run writes no draft; its
saved research stays, so a redraft can continue it."""

import hashlib
import json
import os
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
from http.client import HTTPException
from pathlib import Path
from typing import Literal, TypeVar
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.models.trait import (
    Allele,
    Finding,
    Provenance,
    Source,
    TraitEntry,
    entry_json,
)

from . import acquire as acquire_module
from . import background as background_module
from . import draft as draft_module
from . import findings as findings_module
from . import metrics as metrics_module
from . import refsnp as refsnp_module
from . import sentences as sentences_module
from . import suggest as suggest_module
from . import templates as templates_module
from .assemble import default_alleles, palindromic_warning, studied_alleles
from .cancel import CANCELLED, RunCancelled
from .checks import check_entry
from .llm import LLMClient, LLMConfig
from .seeds import SEEDS_PATH, load_seeds, seed_for
from .types import (
    Acquisition,
    Document,
    Fetch,
    LLMExchange,
    LLMRecord,
    ResolvedMarker,
    RunInputs,
    RunRecord,
    SavedResponse,
    Seed,
    StepRecord,
)

ROOT = Path(__file__).resolve().parents[3]
RUNS_DIR = ROOT / "curation" / "runs"
DRAFTS_DIR = ROOT / "curation" / "drafts"
CACHE_DIR = ROOT / "curation" / "cache" / "refsnp"
LLM_CACHE_DIR = ROOT / "curation" / "cache" / "llm"
MANUAL_DIR = ROOT / "data" / "catalog" / "manual"  # the benchmark entries
PROMPTS_DIR = ROOT / "curation" / "prompts"
GENERATOR = "whoami-research/3"
# Wikipedia asks automated clients for a contact; set WHOAMI_CONTACT to one.
CONTACT = os.environ.get("WHOAMI_CONTACT", "").strip()
USER_AGENT = "whoami-research/3 (educational trait catalog" + (
    f"; {CONTACT})" if CONTACT else ")"
)
RUN_DEADLINE_SECONDS: float | None = None  # no deadline unless one is asked for
INPUTS_FILE = "inputs.json"

T = TypeVar("T")


def default_fetch(url: str) -> tuple[int, bytes]:
    """Plain GET, about three requests a second, error bodies kept."""
    time.sleep(0.34)
    request = Request(
        url,
        headers={
            # Europe PMC's full-text XML answers 406 to a JSON-only Accept header.
            "Accept": "application/json, application/xml;q=0.9, */*;q=0.8",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        response = urlopen(request, timeout=60)
    except HTTPError as error:
        response = error
    except (URLError, OSError, HTTPException) as error:
        raise OSError(f"{url}: {error}") from error
    with response:
        return response.status, response.read()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


RunKind = Literal["research", "redraft", "discover"]
# Which run folders stay once a run ends; see research().
KeepRun = Literal["all", "finished", "none"]


@dataclass
class ActiveRun:
    """One run going on in this process: what it is, the step it is in, its
    record as it grows (steps, warnings) and the event that cancels it."""

    run_id: str
    kind: RunKind
    trait_id: str
    trait_name: str
    started_at: datetime
    record: RunRecord
    model: str | None = None
    step: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)


# The runs inside ``research`` in this process right now, by run id: the
# curator follows them, and tells a run that is still going from one stopped
# while drafting (both have a run.json without ``completed_at``). Runs started
# from the command line are another process and not in it.
RUNNING: dict[str, ActiveRun] = {}


def cancel_run(run_id: str) -> bool:
    """Ask a running run to stop at its next check point; False when it is
    not running in this process."""
    active = RUNNING.get(run_id)
    if active is None:
        return False
    active.cancel.set()
    return True


def draft_method(path: Path) -> str | None:
    """The provenance method of a draft file, read without validating it (a
    manual draft may be half-written); None when unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        method = data["provenance"]["method"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return method if isinstance(method, str) else None


# One local model drafts at a time in this process: Ollama would queue a
# second draft behind the first, and the waiting would count as drafting time
# (``model_seconds`` is wall-clock). Hosted models are not limited.
_LOCAL_MODEL = threading.Lock()
LOCAL_BUSY = (
    "a local model is already drafting in this app; wait until it is done "
    "(one local draft at a time, so drafting times stay true)"
)


class LocalModelBusy(RuntimeError):
    """Another local draft holds the one local-model slot."""


def is_local(llm: LLMClient | None) -> bool:
    return llm is not None and llm.config.endpoint_api == "ollama"


def local_model_busy() -> bool:
    return _LOCAL_MODEL.locked()


def holding_local_model(llm: LLMClient | None, work: Callable[[], T]) -> T:
    """``work()``, holding the local-model slot for its whole length when
    ``llm`` is a local model; ``LocalModelBusy`` if another run holds it."""
    if not is_local(llm):
        return work()
    if not _LOCAL_MODEL.acquire(blocking=False):
        raise LocalModelBusy(LOCAL_BUSY)
    try:
        return work()
    finally:
        _LOCAL_MODEL.release()


REPLACE_TRIES = 10  # Windows refuses a rename while a reader has the file open
REPLACE_WAIT = 0.1  # seconds between two tries


def replace_file(source: Path, target: Path) -> None:
    """``os.replace``, tried again for a moment while another process (the API
    listing runs, a virus scanner) holds ``target`` open; then written in
    place, as before atomic saves, rather than losing the run."""
    for _ in range(REPLACE_TRIES):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(REPLACE_WAIT)
    target.write_bytes(source.read_bytes())
    source.unlink(missing_ok=True)


class Run:
    """One pipeline run; ``record`` is what ends up in ``run.json``."""

    def __init__(
        self,
        seed: Seed,
        run_dir: Path,
        record: RunRecord,
        now: Callable[[], datetime],
        *,
        limit: int = 20,
        deadline_seconds: float | None = RUN_DEADLINE_SECONDS,
    ) -> None:
        self.seed = seed
        self.run_dir = run_dir
        self.record = record
        self.now = now
        self.clock = time.perf_counter()
        self.deadline = (
            None if deadline_seconds is None else self.clock + deadline_seconds
        )
        self.inputs = RunInputs(seed=seed, limit=limit)
        self.active: ActiveRun | None = None

    def check_cancelled(self) -> None:
        if self.active is not None and self.active.cancel.is_set():
            raise RunCancelled(CANCELLED)

    def cancellable(self, fetch: Fetch) -> Fetch:
        """``fetch`` that stops the run before a request once it is cancelled."""

        def get(url: str) -> tuple[int, bytes]:
            self.check_cancelled()
            return fetch(url)

        return get

    def past_deadline(self, name: str) -> bool:
        """True (with a skipped step and a warning) once the run deadline passed."""
        if self.deadline is None or time.perf_counter() <= self.deadline:
            return False
        self.record.steps.append(
            StepRecord(
                name=name, status="skipped", seconds=0, detail="run deadline passed"
            )
        )
        self.record.warnings.append(
            f"{name} was skipped: the run passed its deadline of "
            f"{round(self.deadline - self.clock)} s"
        )
        return True

    def step(self, name: str, work: Callable[[], T], *, fatal: bool = True) -> T | None:
        tick = time.perf_counter()
        if self.active is not None:
            self.active.step = name
        try:
            self.check_cancelled()
            value = work()
        except RunCancelled:
            self.record.steps.append(
                StepRecord(
                    name=name,
                    status="failed",
                    seconds=round(time.perf_counter() - tick, 3),
                    detail=CANCELLED,
                )
            )
            raise
        except Exception as error:  # noqa: BLE001 - every failure is recorded
            detail = f"{type(error).__name__}: {error}"
            self.record.steps.append(
                StepRecord(
                    name=name,
                    status="failed",
                    seconds=round(time.perf_counter() - tick, 3),
                    detail=detail[:2000],
                )
            )
            if fatal:
                raise
            self.record.warnings.append(f"{name} failed: {detail[:500]}")
            return None
        self.record.steps.append(
            StepRecord(
                name=name, status="ok", seconds=round(time.perf_counter() - tick, 3)
            )
        )
        return value

    def save(self) -> None:
        """Write ``inputs.json``, then ``run.json``, each whole or not at all
        (a temporary file renamed into place), so a reader never sees half a
        file and a run with a ``run.json`` always has its inputs."""
        self.record.seconds = round(time.perf_counter() - self.clock, 3)
        for name, model in ((INPUTS_FILE, self.inputs), ("run.json", self.record)):
            temporary = self.run_dir / f"{name}.part"
            temporary.write_text(
                json.dumps(model.model_dump(mode="json"), indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
            replace_file(temporary, self.run_dir / name)

    def recording(self, fetch: Fetch, prefix: str) -> Fetch:
        """``fetch`` that saves every response (or failure) into the run folder
        and ``inputs.json``, like the acquisition does."""

        def get(url: str) -> tuple[int, bytes]:
            self.check_cancelled()  # before the request is listed
            number = sum(r.id.startswith(f"{prefix}-") for r in self.inputs.responses)
            saved = SavedResponse(
                id=f"{prefix}-{number + 1:03d}",
                url=url,
                reason=f"{prefix} request",
                elapsed_seconds=0,
            )
            self.inputs.responses.append(saved)
            tick = time.perf_counter()
            try:
                status, body = fetch(url)
            except Exception as error:
                saved.elapsed_seconds = round(time.perf_counter() - tick, 3)
                saved.error = f"{type(error).__name__}: {error}"[:500]
                raise
            saved.elapsed_seconds = round(time.perf_counter() - tick, 3)
            saved.status = status
            saved.path = f"responses/{saved.id}.json"
            saved.sha256 = hashlib.sha256(body).hexdigest()
            if status != 200:
                saved.error = f"HTTP {status}"
            (self.run_dir / "responses").mkdir(parents=True, exist_ok=True)
            (self.run_dir / saved.path).write_bytes(body)
            return status, body

        return get

    def keep_refsnp(self, rsid: str, marker: ResolvedMarker, cache_dir: Path) -> None:
        """Copy the cached RefSNP record(s) a marker was resolved from into the
        run folder, so a replay needs neither the cache nor the network."""
        current = "rs" + marker.url.rstrip("/").rsplit("/", 1)[-1].removeprefix("rs")
        saved = {response.url for response in self.inputs.responses}
        for name in dict.fromkeys([rsid, current]):
            cached = cache_dir / f"{name}.json"
            url = refsnp_module.REFSNP_URL.format(number=name[2:])
            if url in saved or not cached.is_file():
                continue
            body = cached.read_bytes()
            path = f"responses/refsnp-{name}.json"
            (self.run_dir / "responses").mkdir(parents=True, exist_ok=True)
            (self.run_dir / path).write_bytes(body)
            self.inputs.responses.append(
                SavedResponse(
                    id=f"refsnp-{name}",
                    url=url,
                    reason=f"RefSNP record {name}",
                    path=path,
                    sha256=hashlib.sha256(body).hexdigest(),
                    status=200,
                    elapsed_seconds=0,
                )
            )


def make_run_dir(runs_dir: Path, base: str) -> tuple[str, Path]:
    """``runs_dir/base``, or ``base-2``, ``base-3`` ... when a run of the same
    trait started in the same second."""
    run_id, number = base, 1
    while True:
        run_dir = runs_dir / run_id
        try:
            run_dir.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            number += 1
            run_id = f"{base}-{number}"
            continue
        return run_id, run_dir


def candidate_rsids(seed: Seed) -> list[str]:
    """The seed's markers and nothing else: the curator chooses the markers.
    GWAS lead markers are offered as "marker" suggestions instead."""
    return list(dict.fromkeys(rsid.lower() for rsid in seed.marker_rsids))


def research(
    trait_name: str,
    *,
    seeds_path: Path = SEEDS_PATH,
    runs_dir: Path = RUNS_DIR,
    drafts_dir: Path = DRAFTS_DIR,
    cache_dir: Path = CACHE_DIR,
    prompts_dir: Path = PROMPTS_DIR,
    fetch: Fetch | None = None,
    llm: LLMClient | None = None,
    use_llm: bool = True,
    limit: int = 20,
    overwrite: bool = False,
    now: Callable[[], datetime] = utc_now,
    seed: Seed | None = None,
    deadline_seconds: float | None = RUN_DEADLINE_SECONDS,
    llm_cache_dir: Path | None = None,
    discover: bool = False,
    source_run: str | None = None,
    keep: KeepRun = "all",
) -> RunRecord:
    """One run. ``seed`` replaces the lookup in ``seeds_path`` (a replay passes
    the seed the original run used); model steps are skipped once
    ``deadline_seconds`` have passed, if given; model replies are cached in
    ``llm_cache_dir``, if given. ``discover`` stops after the seed suggestions
    (the deterministic findings and the sentence scan run first, so effect
    suggestions appear): no model, no draft, nothing written but the run
    folder. ``source_run`` is the research run a resume reads (default: this
    run itself), kept in ``run.json`` for the model comparison. ``keep`` says
    which run folders stay: "all" (the command line and the experiment keep
    every record), "finished" (a failed or cancelled run leaves nothing) or
    "none" (the folder is removed when the run ends, e.g. a discovery)."""
    started = now()
    warnings: list[str] = []
    if seed is None:
        seed, warnings = seed_for(trait_name, load_seeds(seeds_path))
    run_id, run_dir = make_run_dir(
        runs_dir, f"{seed.trait_id}-{started:%Y%m%dT%H%M%SZ}"
    )
    record = RunRecord(
        run_id=run_id,
        trait_id=seed.trait_id,
        source_run=source_run or run_id,
        trait_name=seed.name,
        started_at=started,
        warnings=warnings,
    )
    run = Run(
        seed, run_dir, record, now, limit=limit, deadline_seconds=deadline_seconds
    )
    kind: RunKind = "discover" if discover else "redraft" if source_run else "research"
    active = ActiveRun(
        run_id=run_id,
        kind=kind,
        trait_id=seed.trait_id,
        trait_name=seed.name,
        started_at=started,
        record=record,
        model=llm.config.model if llm and use_llm and not discover else None,
    )
    run.active = active
    get = run.cancellable(fetch or default_fetch)
    RUNNING[run_id] = active
    try:
        if not discover and not seed.marker_rsids:  # before any request is made
            raise RuntimeError(
                "the seed lists no marker; run Discover and accept a marker "
                "suggestion first"
            )
        if not discover and seed.effect and seed.effect.results is None:
            raise RuntimeError(templates_module.NO_RESULTS)
        client = None if discover else _client(llm, use_llm, run, llm_cache_dir)
        if client is not None:
            client.cancel = active.cancel
        active.model = client.config.model if client is not None else None
        options = {"discover": True} if discover else {}
        acquisition = run.step(
            "acquire",
            lambda: acquire_module.acquire(
                seed, destination=run_dir, fetch=get, limit=limit, **options
            ),
            fatal=False,
        ) or Acquisition(warnings=["acquisition produced nothing"])
        record.warnings.extend(acquisition.warnings)
        run.inputs.responses.extend(acquisition.responses)

        resolved: dict[str, ResolvedMarker] = {}
        refsnp_fetch = run.recording(get, "refsnp")
        for rsid in candidate_rsids(seed):
            marker = run.step(
                f"resolve {rsid}",
                partial(
                    refsnp_module.resolve, rsid, cache_dir=cache_dir, fetch=refsnp_fetch
                ),
                fatal=False,
            )
            if marker is not None:
                resolved[marker.rsid] = marker
                record.warnings.extend(marker.warnings)
                run.keep_refsnp(rsid, marker, cache_dir)
        if discover and not resolved:
            _suggest(run, seed, acquisition, resolved, [])
            return record  # the finally clause saves the run
        if not resolved:
            raise RuntimeError("no marker could be resolved; nothing to draft")

        structured = run.step(
            "findings",
            lambda: findings_module.structured_findings(seed, acquisition, resolved),
        )
        assert structured is not None
        sources, findings = structured
        # The model no longer reads papers for findings: the curator declares
        # the effect, and the sentence scan finds sentences by rules alone.
        scanned = run.step(
            "sentence_findings",
            lambda: sentences_module.sentence_findings(
                seed, acquisition, resolved, sources, findings
            ),
            fatal=False,
        )
        findings = scanned if scanned is not None else findings
        # Discover stops here: the findings feed the effect suggestions, and
        # neither a model nor a draft is needed for them.
        _suggest(run, seed, acquisition, resolved, findings)
        if discover:
            return record

        effect = seed.effect
        alleles: dict[str, list[Allele]] = {}
        for rsid, marker in resolved.items():
            # The declared allele chooses the pair of its marker; any other
            # marker is read as its reference and most frequent alternate.
            letter = effect.allele if effect and effect.rsid == rsid else None
            chosen = run.step(
                f"studied_alleles {rsid}",
                partial(studied_alleles, marker, letter),
                fatal=False,
            )
            if chosen is None:  # the declared allele is not at this site
                pair = default_alleles(marker)
                warning = palindromic_warning(rsid, pair)
                record.warnings.append(
                    f"{rsid}: the reference and the most frequent alternate "
                    f"({'/'.join(pair)}) are studied instead"
                )
            else:
                pair, warning = chosen
            alleles[rsid] = pair
            if warning:
                record.warnings.append(warning)
        paper = None  # the document the effect is cited to
        if effect is not None:
            documents = acquisition.documents
            if effect.pmid is None:
                paper = findings_module.pick_paper(seed, documents, resolved)
            else:
                paper = next((d for d in documents if d.pmid == effect.pmid), None)
            declared = templates_module.declared_finding(
                effect,
                f"f{findings_module.next_finding_id(findings)}",
                sources,
                alleles.get(effect.rsid),
                picked=paper.pmid if paper and effect.pmid is None else None,
            )
            if declared is None and effect.pmid is None:
                if effect.rsid in resolved:  # else the marker is the problem
                    record.warnings.append(
                        "no paper found for the effect: no title or abstract names "
                        "the marker or its gene with a trait word; enter a PMID"
                    )
            elif declared is None:
                record.warnings.append(
                    f"the declared effect's paper PMID {effect.pmid} was not fetched; "
                    "the declaration has no source to cite"
                )
            else:
                findings = [*findings, declared]
                if effect.pmid is None and paper is not None:
                    record.warnings.append(
                        f"the run cited the effect to {paper.title!r} (PMID "
                        f"{paper.pmid}); check that it states the effect"
                    )
                    sources = [
                        (
                            templates_module.picked_source(s)
                            if s.id == declared.source_id
                            else s
                        )
                        for s in sources
                    ]
        plan = templates_module.plan_entry(seed, resolved, alleles, findings)
        # The most informative sentences about the deciding (or first) marker
        # and the trait, for the prompt; kept as context findings so the
        # texts can cite their papers. ``snippet_ids`` are those findings, in
        # prompt order.
        snippets = sentences_module.snippets(
            seed, acquisition.documents, resolved, plan.primary, paper
        )
        findings, record.snippet_ids = snippet_findings(snippets, findings)
        if len(snippets) < 3:
            record.warnings.append(
                f"only {len(snippets)} snippet(s) name the marker or its gene "
                "and a trait word"
            )
        # What the genes do (NCBI Gene) and what people notice (Wikipedia),
        # for the model's prompt only (the template drafter does not use it).
        # Saved like every other response, so a resume reads it offline.
        if client is not None:
            found = run.step(
                "background",
                lambda: background_module.background(
                    seed,
                    resolved[plan.primary].gene,
                    [sentence for _, sentence in snippets],
                    run.recording(
                        # Live runs keep the answers; a replay or resume reads
                        # only what its run saved, so its input stays the same.
                        (
                            background_module.cached(
                                get, cache_dir.parent / "background"
                            )
                            if fetch is None
                            else get
                        ),
                        "background",
                    ),
                ),
                fatal=False,
            )
            if found is not None:
                record.background, background_warnings = found
                record.warnings.extend(background_warnings)
        rated = templates_module.evidence(
            seed,
            plan,
            resolved,
            findings,
            sources,
            acquisition.documents,
            acquisition.marker_gwas_failed,
        )
        if acquisition.marker_gwas_failed:
            unsaved = any(
                "rs_id=" in response.url
                and "not fetched by the original run" in (response.error or "")
                for response in acquisition.responses
            )
            reason = (
                "is not in the saved run (it predates the lookup; draft the trait "
                "again for a full evidence level)"
                if unsaved
                else "failed"
            )
            rests = (
                "; the evidence level rests on the papers alone"
                if rated[0] != "strong"
                else ""
            )
            record.warnings.append(
                f"the GWAS Catalog lookup of the deciding marker {reason}{rests}"
            )

        # "Included research" is what the findings cite; searched papers that
        # contributed no finding do not become sources of the entry.
        cited = {finding.source_id for finding in findings}
        sources = [source for source in sources if source.id in cited]

        record.warnings.extend(
            templates_module.why_educational(run.seed, resolved, alleles)
        )

        provenance = Provenance(
            method="pipeline",
            run_id=run_id,
            generator=GENERATOR,
            prompt_version=draft_module.prompt_version(prompts_dir),
            drafted_at=now(),
        )
        # Every request is made by now (the background was the last), so the
        # run can be resumed even if the process is killed while the model
        # drafts; the ``finally`` clause below cannot run after a kill. A
        # failed early save only costs that safety net, never the draft.
        record.researched = True
        try:
            run.save()
        except OSError as error:
            record.warnings.append(
                f"the run could not be saved before drafting: {error}"
            )
        entry = _draft(
            run,
            client,
            resolved,
            alleles,
            sources,
            findings,
            provenance,
            prompts_dir,
            rated,
        )
        if client is not None:
            record.warnings.extend(client.context_warnings())
        checks = run.step(
            "checks",
            lambda: check_entry(
                entry, resolved, acquisition.documents, effect=seed.effect
            ),
        )
        record.checks = checks or []
        record.metrics = _measure(entry, record, snippets, client)
        run.check_cancelled()  # cancelled during the checks: no draft either
        record.draft_path = _write_draft(run, entry, drafts_dir, overwrite)
    except RunCancelled:
        record.error = CANCELLED
        record.cancelled = True
    except Exception as error:  # noqa: BLE001 - recorded in run.json and returned
        record.error = f"{type(error).__name__}: {error}"
    finally:
        record.completed_at = now()
        try:
            if keep == "none" or (keep == "finished" and record.error):
                shutil.rmtree(run_dir, ignore_errors=True)
            else:
                run.save()
        finally:
            RUNNING.pop(run_id, None)
    return record


def _suggest(
    run: Run,
    seed: Seed,
    acquisition: Acquisition,
    resolved: dict[str, ResolvedMarker],
    findings: list[Finding],
) -> None:
    """Seed entries for the curator to accept, with the sentences behind them."""
    found = run.step(
        "suggestions",
        lambda: suggest_module.suggest_seed(seed, acquisition, resolved, findings),
        fatal=False,
    )
    run.record.suggestions = found or []


def _measure(
    entry: TraitEntry,
    record: RunRecord,
    snippets: list[tuple[Document, str]],
    client: LLMClient | None,
) -> dict[str, float | str]:
    """The draft's measures for the model comparison (``metrics.py``),
    against the hand-written entry when the trait has one. When the model
    really answered (not all from the reply cache), Ollama is asked how much
    of the model sat on the GPU. A failure is a warning: the measures never
    stop a run."""
    sources = " ".join(sentence for _, sentence in snippets)
    if record.background is not None:
        genes = " ".join(record.background.genes.values())
        sources += f" {genes} {record.background.everyday}"
    manual = MANUAL_DIR / f"{record.trait_id}.json"
    try:
        benchmark = (
            TraitEntry.model_validate_json(manual.read_text(encoding="utf-8"))
            if manual.is_file()
            else None
        )
        found = metrics_module.measure(entry, record, sources, benchmark)
    except Exception as error:  # noqa: BLE001 - a measure is never worth a run
        record.warnings.append(f"metrics failed: {type(error).__name__}: {error}")
        return {}
    answered = record.llm is not None and any(
        not call.cached for call in record.llm.exchanges
    )
    if (
        answered
        and client is not None
        and record.drafter == "llm"
        and client.config.endpoint_api == "ollama"
    ):
        share = metrics_module.gpu_share(client.config.base_url, client.config.model)
        if share is not None:
            found["gpu_share"] = share
    return found


def _llm_record(client: LLMClient, prompt_version: str | None) -> LLMRecord:
    return LLMRecord(
        base_url=client.config.base_url,
        model=client.config.model,
        prompt_version=prompt_version,
        calls=client.calls,
        exchanges=[LLMExchange.model_validate(e) for e in client.exchanges],
    )


def _client(
    llm: LLMClient | None, use_llm: bool, run: Run, cache_dir: Path | None
) -> LLMClient | None:
    if not use_llm:
        return None
    client = llm or LLMClient(LLMConfig.from_env())
    if client.log_dir is None:
        client.log_dir = run.run_dir / "llm"
    if client.cache_dir is None:
        client.cache_dir = cache_dir
    run.record.llm = LLMRecord(
        base_url=client.config.base_url, model=client.config.model
    )
    if not client.available():
        run.record.warnings.append(
            f"{client.problem or f'no model endpoint at {client.config.base_url}'}; "
            "the template drafter is used (set WHOAMI_LLM_BASE_URL / "
            "WHOAMI_LLM_MODEL, or run Ollama)"
        )
        return None
    if client.problem:  # a server that lists its models in its own form
        run.record.warnings.append(f"{client.problem}; the model is called anyway")
    return client


def _draft(
    run: Run,
    client: LLMClient | None,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    provenance: Provenance,
    prompts_dir: Path,
    rated: templates_module.Rating,
) -> TraitEntry:
    entry: TraitEntry | None = None
    if client is not None and not run.past_deadline("draft_llm"):
        repaired: list[str] = []
        entry = run.step(
            "draft_llm",
            lambda: draft_module.draft_entry(
                run.seed,
                resolved,
                alleles,
                sources,
                findings,
                llm=client,
                prompts_dir=prompts_dir,
                provenance=provenance,
                snippet_ids=run.record.snippet_ids,
                background=run.record.background,
                notes=repaired,
                tally=run.record.tally,
                rated=rated,
            ),
            fatal=False,
        )
        run.record.llm = _llm_record(client, provenance.prompt_version)
        if entry is not None:
            run.record.drafter = "llm"
            run.record.warnings.extend(repaired)
            return entry
    entry = run.step(
        "draft_template",
        lambda: templates_module.draft_entry(
            run.seed,
            resolved,
            alleles,
            sources,
            findings,
            provenance=provenance.model_copy(update={"prompt_version": None}),
            rated=rated,
        ),
    )
    assert entry is not None
    run.record.drafter = "template"
    return entry


def snippet_findings(
    chosen: list[tuple[Document, str]], findings: list[Finding]
) -> tuple[list[Finding], list[str]]:
    """``findings`` with each snippet as a context finding of its paper (the
    sentence as statement and verbatim quote), and the ids of the snippets'
    findings in order. A sentence the paper already has as a finding (a
    sentence-scan finding) keeps that finding and its id."""
    found = list(findings)
    by_quote = {(f.source_id, f.quote): f.id for f in findings if f.quote}
    ids: list[str] = []
    for document, sentence in chosen:
        source_id = findings_module.source_id_of(document)
        known = by_quote.get((source_id, sentence))
        if known is None:
            abstract = " ".join(document.abstract.split())
            if sentence == document.title:
                where = "Title"
            elif sentence in abstract:
                where = "Abstract"
            else:
                where = "Full text"
            known = f"f{findings_module.next_finding_id(found)}"
            found.append(
                Finding(
                    id=known,
                    source_id=source_id,
                    statement=sentence,
                    locator=f"{where} (snippet)",
                    support="context",
                    quote=sentence,
                )
            )
            by_quote[(source_id, sentence)] = known
        ids.append(known)
    return found, ids


def _write_draft(run: Run, entry: TraitEntry, drafts_dir: Path, overwrite: bool) -> str:
    payload = json.dumps(entry_json(entry), indent=2, ensure_ascii=False) + "\n"
    (run.run_dir / "draft.json").write_text(payload, encoding="utf-8", newline="\n")
    drafts_dir.mkdir(parents=True, exist_ok=True)
    target = drafts_dir / f"{entry.id}.json"
    # Only a readable pipeline draft is replaced: never a manual one, and
    # never a file that cannot be read (it may be a manual draft too).
    if target.exists() and draft_method(target) != "pipeline":
        run.record.warnings.append(
            f"{target.name} is a manual draft or cannot be read, and was kept: "
            "pipeline output only replaces a pipeline draft; the new draft is "
            f"{run.run_dir.name}/draft.json"
        )
        return str(run.run_dir / "draft.json")
    if target.exists() and not overwrite:
        run.record.warnings.append(
            f"{target.name} already exists and was kept; the new draft is "
            f"{run.run_dir.name}/draft.json (to replace it: 'Overwrite an "
            "existing draft' in the curator, --overwrite on the command line)"
        )
        return str(run.run_dir / "draft.json")
    target.write_text(payload, encoding="utf-8", newline="\n")
    return str(target)
