"""The orchestrator: ``research("Lactose digestion ability")`` -> a draft entry.

Every step is timed and recorded in ``curation/runs/<run_id>/run.json``;
failures are recorded there, never hidden. The model drafter is used when an
endpoint answers, otherwise the template drafter; the draft always validates.

``inputs.json`` next to it keeps the seed, the limit and every saved response
(acquisition and RefSNP) with its URL and SHA-256: the input of ``replay``.

A run has no deadline by default: a slow local model is slow, not broken, and
the client's idle timeout catches a silent one. ``deadline_seconds`` (the
CLI's ``--deadline``) still skips model steps once a run is older. With
``llm_cache_dir`` every model reply is kept under the hash of its request, so
a re-run or ``resume`` repeats no finished model call."""

import hashlib
import json
import time
from collections.abc import Callable
from datetime import datetime, timezone
from functools import partial
from http.client import HTTPException
from pathlib import Path
from typing import TypeVar
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.models.trait import Allele, Finding, Provenance, Source, TraitEntry

from . import acquire as acquire_module
from . import draft as draft_module
from . import findings as findings_module
from . import refsnp as refsnp_module
from . import templates as templates_module
from .assemble import default_alleles, palindromic_warning, studied_alleles
from .checks import check_entry
from .llm import LLMClient, LLMConfig
from .seeds import SEEDS_PATH, load_seeds, seed_for
from .types import (
    Acquisition,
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
PROMPTS_DIR = ROOT / "curation" / "prompts"
GENERATOR = "whoami-research/3"
MAX_MARKERS = 4
USER_AGENT = "whoami-research/3 (educational trait catalog)"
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


class Run:
    """One pipeline run; ``record`` is what ends up in ``run.json``."""

    def __init__(
        self,
        seed: Seed,
        run_dir: Path,
        record: RunRecord,
        now: Callable[[], datetime],
        *,
        limit: int = 10,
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
        try:
            value = work()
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
        self.record.seconds = round(time.perf_counter() - self.clock, 3)
        for name, model in (("run.json", self.record), (INPUTS_FILE, self.inputs)):
            (self.run_dir / name).write_text(
                json.dumps(model.model_dump(mode="json"), indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
            )

    def recording(self, fetch: Fetch, prefix: str) -> Fetch:
        """``fetch`` that saves every response (or failure) into the run folder
        and ``inputs.json``, like the acquisition does."""

        def get(url: str) -> tuple[int, bytes]:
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


def literature_allele(rsid: str, findings: list[Finding], seed: Seed) -> str | None:
    """The allele a supporting finding names for a marker, if any; a finding
    about the trait itself (its phenotype matches) comes first. Context and
    contradicting findings never choose the allele."""
    supporting = [
        finding
        for finding in findings
        if finding.rsid == rsid and finding.allele and finding.support == "supports"
    ]
    matching = [
        f for f in supporting if templates_module.phenotype_matches(f.phenotype, seed)
    ]
    first = next(iter([*matching, *supporting]), None)
    return first.allele if first is not None else None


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


def candidate_rsids(seed: Seed, acquisition: Acquisition) -> list[str]:
    """Seed markers first, then GWAS lead markers, at most ``MAX_MARKERS``."""
    rsids = list(seed.rsids)
    for association in acquisition.associations:
        if association.rsid and association.rsid.lower().startswith("rs"):
            rsids.append(association.rsid.lower())
    return list(dict.fromkeys(rsids))[:MAX_MARKERS]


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
    limit: int = 10,
    overwrite: bool = False,
    now: Callable[[], datetime] = utc_now,
    seed: Seed | None = None,
    deadline_seconds: float | None = RUN_DEADLINE_SECONDS,
    llm_cache_dir: Path | None = None,
) -> RunRecord:
    """One run. ``seed`` replaces the lookup in ``seeds_path`` (a replay passes
    the seed the original run used); model steps are skipped once
    ``deadline_seconds`` have passed, if given; model replies are cached in
    ``llm_cache_dir``, if given."""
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
        trait_name=seed.name,
        started_at=started,
        warnings=warnings,
    )
    run = Run(
        seed, run_dir, record, now, limit=limit, deadline_seconds=deadline_seconds
    )
    get = fetch or default_fetch
    try:
        client = _client(llm, use_llm, run, llm_cache_dir)
        acquisition = run.step(
            "acquire",
            lambda: acquire_module.acquire(
                seed, destination=run_dir, fetch=get, limit=limit
            ),
            fatal=False,
        ) or Acquisition(warnings=["acquisition produced nothing"])
        record.warnings.extend(acquisition.warnings)
        run.inputs.responses.extend(acquisition.responses)

        resolved: dict[str, ResolvedMarker] = {}
        refsnp_fetch = run.recording(get, "refsnp")
        for rsid in candidate_rsids(seed, acquisition):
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
        if not resolved:
            raise RuntimeError("no marker could be resolved; nothing to draft")

        structured = run.step(
            "findings",
            lambda: findings_module.structured_findings(seed, acquisition, resolved),
        )
        assert structured is not None
        sources, findings = structured
        if client is not None and not run.past_deadline("llm_findings"):
            extra = run.step(
                "llm_findings",
                lambda: findings_module.llm_findings(
                    seed,
                    acquisition,
                    resolved,
                    sources,
                    findings,
                    llm=client,
                    prompts_dir=prompts_dir,
                    deadline=run.deadline,
                ),
                fatal=False,
            )
            findings = [*findings, *(extra or [])]
            # The calls are recorded now: the draft step may be skipped later.
            run.record.llm = _llm_record(
                client, draft_module.prompt_version(prompts_dir)
            )
            # Dropped quotes and model errors are appended during that step.
            record.warnings.extend(
                warning
                for warning in acquisition.warnings
                if warning not in record.warnings
            )

        # "Included research" is what the findings cite; searched papers that
        # contributed no finding do not become sources of the entry.
        cited = {finding.source_id for finding in findings}
        sources = [source for source in sources if source.id in cited]

        alleles: dict[str, list[Allele]] = {}
        for rsid, marker in resolved.items():
            chosen = run.step(
                f"studied_alleles {rsid}",
                partial(
                    studied_alleles, marker, literature_allele(rsid, findings, seed)
                ),
                fatal=False,
            )
            if chosen is None:  # the reported allele is not at this site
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
        record.warnings.extend(
            templates_module.why_educational(run.seed, resolved, alleles, findings)
        )

        provenance = Provenance(
            method="pipeline",
            run_id=run_id,
            generator=GENERATOR,
            prompt_version=draft_module.prompt_version(prompts_dir),
            drafted_at=now(),
        )
        entry = _draft(
            run,
            client,
            resolved,
            alleles,
            sources,
            findings,
            acquisition,
            provenance,
            prompts_dir,
        )
        if client is not None:
            record.warnings.extend(client.context_warnings())
        checks = run.step(
            "checks", lambda: check_entry(entry, resolved, acquisition.documents)
        )
        record.checks = checks or []
        record.draft_path = _write_draft(run, entry, drafts_dir, overwrite)
    except Exception as error:  # noqa: BLE001 - recorded in run.json, then re-raised
        record.error = f"{type(error).__name__}: {error}"
    finally:
        record.completed_at = now()
        run.save()
    return record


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
            f"no model endpoint at {client.config.base_url}; the template drafter "
            "is used (set WHOAMI_LLM_BASE_URL / WHOAMI_LLM_MODEL, or run Ollama)"
        )
        return None
    return client


def _draft(
    run: Run,
    client: LLMClient | None,
    resolved: dict[str, ResolvedMarker],
    alleles: dict[str, list[Allele]],
    sources: list[Source],
    findings: list[Finding],
    acquisition: Acquisition,
    provenance: Provenance,
    prompts_dir: Path,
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
                acquisition.documents,
                llm=client,
                prompts_dir=prompts_dir,
                provenance=provenance,
                notes=repaired,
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
        ),
    )
    assert entry is not None
    run.record.drafter = "template"
    return entry


def _write_draft(run: Run, entry: TraitEntry, drafts_dir: Path, overwrite: bool) -> str:
    payload = (
        json.dumps(entry.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"
    )
    (run.run_dir / "draft.json").write_text(payload, encoding="utf-8")
    drafts_dir.mkdir(parents=True, exist_ok=True)
    target = drafts_dir / f"{entry.id}.json"
    if target.exists() and not overwrite:
        run.record.warnings.append(
            f"{target.name} already exists and was kept; the new draft is "
            f"{run.run_dir.name}/draft.json (pass --overwrite to replace it)"
        )
        return str(run.run_dir / "draft.json")
    target.write_text(payload, encoding="utf-8")
    return str(target)
