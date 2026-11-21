"""Curator routes, mounted only when ``WHOAMI_CURATOR=1``: list, read, save,
preview, delete and approve entries, write a manual draft from nothing, build a
trait's seed from discovery suggestions, and run, follow and cancel the
research pipeline for one trait."""

from functools import partial
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from backend.models.api import (
    ActiveRunInfo,
    AlleleChoice,
    ApproveRequest,
    ApproveResponse,
    CatalogName,
    CatalogStatus,
    CuratorStatus,
    DiscoverRequest,
    DiscoverResponse,
    EntryDetail,
    EntryLocation,
    EntrySummary,
    FirstPassResponse,
    ModelInfo,
    NewDraftRequest,
    PreviewRequest,
    PreviewResponse,
    RedraftRequest,
    RefSnpInfo,
    ResearchRequest,
    ResearchResponse,
    RunSummary,
    SaveEntryRequest,
    SaveSeedRequest,
)
from backend.models.trait import TraitEntry, all_genotypes
from backend.services import curator
from backend.services.catalog import Catalog, load_catalog
from backend.services.preview import preview
from backend.services.research import models as models_module
from backend.services.research import refsnp
from backend.services.research.assemble import palindromic_warning, studied_alleles
from backend.services.research.llm import LLMClient, LLMConfig
from backend.services.research.replay import ReplayError, resume
from backend.services.research.run import (
    LOCAL_BUSY,
    RUNNING,
    LocalModelBusy,
    cancel_run,
    default_fetch,
    draft_method,
    holding_local_model,
    is_local,
    local_model_busy,
    research,
)
from backend.services.research.seeds import (
    apply_suggestions,
    load_seeds,
    save_seed,
    seeds_path,
)
from backend.services.research.types import Fetch, RunRecord, Seed

router = APIRouter(prefix="/curator", tags=["curator"])


def _paths() -> curator.CuratorPaths:
    return curator.CuratorPaths.from_env()


def _catalogs(request: Request) -> dict[str, Catalog]:
    catalogs = getattr(request.state, "catalogs", None)
    if catalogs is None:
        raise HTTPException(503, "Catalogs have not been loaded")
    return dict(catalogs)


@router.get("/status", response_model=CuratorStatus)
async def read_status(request: Request) -> CuratorStatus:
    paths = _paths()
    try:
        profile = models_module.pick(models_module.load_models(), None)
        base_url, model = profile.base_url, profile.model
    except (OSError, ValueError, KeyError):  # a broken models.json: the defaults
        base_url, model = LLMConfig.base_url, LLMConfig.model
    drafts = (
        len(list(paths.drafts_dir.glob("*.json"))) if paths.drafts_dir.is_dir() else 0
    )
    return CuratorStatus(
        catalogs=[
            CatalogStatus(
                name=catalog.name, approved=len(catalog.traits), skipped=catalog.skipped
            )
            for catalog in _catalogs(request).values()
        ],
        drafts=drafts,
        llm_base_url=base_url,
        llm_model=model,
    )


@router.get("/entries", response_model=list[EntrySummary])
async def list_entries() -> list[EntrySummary]:
    return await run_in_threadpool(curator.list_entries, _paths())


def _http_error(error: curator.CuratorError) -> HTTPException:
    if isinstance(error, curator.EntryNotFound):
        return HTTPException(404, str(error))
    if isinstance(
        error, (curator.ApprovalConflict, curator.EntryChanged, curator.EntryConflict)
    ):
        return HTTPException(409, str(error))
    return HTTPException(422, str(error))


def _reload_catalog(request: Request, name: CatalogName, root: Path) -> None:
    """The served catalog picks up a written file without a restart."""
    _catalogs(request)  # 503 when the app has not started
    request.state.catalogs[name] = load_catalog(name, root)


@router.post("/entries/drafts", response_model=EntryDetail, status_code=201)
async def create_draft(body: NewDraftRequest) -> EntryDetail:
    """A new, empty manual draft; 409 when the trait already has a draft."""
    try:
        return await run_in_threadpool(
            curator.create_draft,
            _paths(),
            body.trait_id,
            body.name,
            body.category,
            body.results,
        )
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.delete("/entries/drafts/{trait_id}", status_code=204)
async def delete_draft(trait_id: str, expected_sha256: str) -> None:
    """Delete a draft for good (no trash folder). ``expected_sha256`` is the
    hash the page showed; 409 when the file changed since."""
    try:
        await run_in_threadpool(
            curator.delete_draft, _paths(), trait_id, expected_sha256
        )
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.post("/entries/drafts/{trait_id}/first-pass", response_model=FirstPassResponse)
async def take_first_pass(trait_id: str) -> FirstPassResponse:
    """Copy a complete manual draft to curation/first-pass/manual, once."""
    try:
        path = await run_in_threadpool(curator.take_first_pass, _paths(), trait_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error
    return FirstPassResponse(path=str(path))


@router.post("/preview", response_model=PreviewResponse)
async def preview_entry(body: PreviewRequest, request: Request) -> PreviewResponse:
    """The public pages of an entry as the editor holds it, saved or not. The
    rsID pages are built with the served catalog of the entry's method."""
    if (body.entry is None) == (body.draft is None):
        raise HTTPException(422, "send either a complete entry or a manual draft")
    # A manual draft is always of the manual method; an entry names its own.
    method = body.entry.provenance.method if body.entry else "manual"
    served = _catalogs(request).get(method)
    return await run_in_threadpool(preview, body.entry, body.draft, served)


@router.get("/entries/{location}/{trait_id}", response_model=EntryDetail)
async def read_entry(location: EntryLocation, trait_id: str) -> EntryDetail:
    try:
        return await run_in_threadpool(curator.get_entry, _paths(), location, trait_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.put("/entries/{location}/{trait_id}", response_model=EntryDetail)
async def save_entry(
    location: EntryLocation, trait_id: str, body: SaveEntryRequest, request: Request
) -> EntryDetail:
    paths = _paths()
    try:
        detail = await run_in_threadpool(
            curator.save_entry,
            paths,
            location,
            trait_id,
            body.entry,
            body.expected_sha256,
            body.draft,
        )
    except curator.CuratorError as error:
        raise _http_error(error) from error
    if location != "drafts":
        # An edited catalog file stops being served; the old text must not linger.
        _reload_catalog(request, location, paths.catalog_root)
    return detail


@router.post("/entries/{location}/{trait_id}/approve", response_model=ApproveResponse)
async def approve_entry(
    location: EntryLocation, trait_id: str, body: ApproveRequest, request: Request
) -> ApproveResponse:
    paths = _paths()
    try:
        summary, path, digest = await run_in_threadpool(
            curator.approve_entry,
            paths,
            location,
            trait_id,
            body.reviewer,
            body.catalog,
            body.force,
            body.overwrite,
            body.expected_sha256,
        )
    except curator.CuratorError as error:
        raise _http_error(error) from error
    catalog = summary.location
    if catalog != "drafts":  # always a catalog; the check narrows the type
        _reload_catalog(request, catalog, paths.catalog_root)
    return ApproveResponse(summary=summary, path=str(path), approved_sha256=digest)


def _inside(path: Path, folder: Path) -> bool:
    return path.resolve().parent == folder.resolve()


@router.post("/research", response_model=ResearchResponse)
async def run_research(body: ResearchRequest) -> ResearchResponse:
    """Answers when the draft is written. The run goes on in a worker thread
    when the client goes away (a closed tab), so the draft still appears."""
    paths = _paths()
    llm = _client(body.model_id) if body.use_llm else None
    _refuse_a_second_local_draft(llm)
    try:
        record = await run_in_threadpool(
            holding_local_model,
            llm,
            partial(
                research,
                body.trait,
                seeds_path=seeds_path(),
                runs_dir=paths.runs_dir,
                drafts_dir=paths.drafts_dir,
                cache_dir=paths.cache_dir,
                llm_cache_dir=paths.cache_dir.parent / "llm",
                llm=llm,
                use_llm=body.use_llm,
                limit=body.limit,
                overwrite=body.overwrite,
                keep="finished",  # a failed or cancelled run leaves nothing
            ),
        )
    except LocalModelBusy as error:  # taken between the check and the start
        raise HTTPException(409, str(error)) from error
    return _response(record, paths)


def _refuse_a_second_local_draft(llm: LLMClient | None) -> None:
    """409 while a local model drafts in this app: a second local draft would
    wait in Ollama's queue, and its waiting would count as drafting time. The
    worker thread holds the slot itself (``holding_local_model``), so a tab
    closed meanwhile does not free it early."""
    if is_local(llm) and local_model_busy():
        raise HTTPException(409, LOCAL_BUSY)


def _response(record: RunRecord, paths: curator.CuratorPaths) -> ResearchResponse:
    """What a run wrote: the drafts-folder entry, or why there is none."""
    if record.error or not record.draft_path:
        return ResearchResponse(run=record, draft=None, message="No draft was written.")
    written = Path(record.draft_path)
    if not _inside(written, paths.drafts_dir):
        # The drafts folder already had this trait and overwrite was off, or
        # it is a manual draft: the new draft only exists in the run folder.
        kept = paths.drafts_dir / f"{record.trait_id}.json"
        method = draft_method(kept)
        why = (
            "is a manual draft, which pipeline output never replaces"
            if method == "manual"
            else "cannot be read as a pipeline draft, so it was kept"
            if method != "pipeline"
            else "already existed and was kept"
        )
        return ResearchResponse(
            run=record,
            draft=None,
            message=f"drafts/{record.trait_id}.json {why}; the new draft is {written}",
        )
    try:
        draft = curator.get_entry(paths, "drafts", record.trait_id).summary
    except curator.CuratorError as error:
        return ResearchResponse(run=record, draft=None, message=str(error))
    return ResearchResponse(run=record, draft=draft)


# -- models and saved runs: draft with another model, compare, use a draft ------


def _client(model_id: str | None) -> LLMClient:
    """The client of a model from ``curation/models.json``; 422 for an unknown
    model or a hosted one whose key is not set."""
    try:
        profile = models_module.pick(models_module.load_models(), model_id)
    except KeyError as error:
        raise HTTPException(422, f"unknown model {model_id!r}") from error
    except (OSError, ValueError) as error:
        raise HTTPException(500, f"curation/models.json: {error}") from error
    missing = models_module.missing_key(profile)
    if missing:
        raise HTTPException(422, f"{profile.label} needs the key in {missing}")
    return LLMClient(models_module.config_for(profile))


def model_infos(paths: curator.CuratorPaths) -> list[ModelInfo]:
    """Every profile, whether it answers now, and how long its drafts took."""
    models = models_module.load_models()
    seconds = curator.drafting_seconds(paths)
    infos = []
    for profile in models.models:
        problem = None
        missing = models_module.missing_key(profile)
        if missing:
            problem = f"set the environment variable {missing}"
        else:
            client = LLMClient(models_module.config_for(profile))
            if not client.available():
                problem = client.problem or "the model does not answer"
        times = sorted(seconds.get(profile.model, []))
        infos.append(
            ModelInfo(
                id=profile.id,
                label=profile.label,
                provider=profile.provider,
                model=profile.model,
                notes=profile.notes,
                default=profile.id == models.default,
                available=problem is None,
                problem=problem,
                runs=len(times),
                median_seconds=times[len(times) // 2] if times else None,
            )
        )
    return infos


@router.get("/models", response_model=list[ModelInfo])
async def list_models() -> list[ModelInfo]:
    try:
        return await run_in_threadpool(model_infos, _paths())
    except (OSError, ValueError) as error:
        raise HTTPException(500, f"curation/models.json: {error}") from error


@router.get("/runs", response_model=list[RunSummary])
async def list_runs(trait_id: str) -> list[RunSummary]:
    try:
        return await run_in_threadpool(curator.list_runs, _paths(), trait_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.get("/runs/active", response_model=list[ActiveRunInfo])
async def list_active_runs() -> list[ActiveRunInfo]:
    """The runs going on in this API now; the page polls it to follow them."""
    return curator.active_runs()


@router.get("/runs/{run_id}", response_model=RunRecord)
async def read_run(run_id: str) -> RunRecord:
    """A run's full record (steps, checks, warnings): live while it runs."""
    try:
        return await run_in_threadpool(curator.run_record, _paths(), run_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.post("/runs/{run_id}/cancel", response_model=ActiveRunInfo)
async def cancel(run_id: str) -> ActiveRunInfo:
    """Stop a run at its next check point (a step, a request or a line of the
    model's reply). While a local model is still loading or reading the
    prompt, that is its first output. It is recorded as cancelled and writes
    no draft; its research stays for a redraft."""
    if not cancel_run(run_id):
        raise HTTPException(404, f"run {run_id} is not running in this app")
    found = next((a for a in curator.active_runs() if a.run_id == run_id), None)
    if found is None:  # it ended in the meantime
        raise HTTPException(404, f"run {run_id} is not running in this app")
    return found


@router.get("/runs/{run_id}/draft", response_model=TraitEntry)
async def read_run_draft(run_id: str) -> TraitEntry:
    try:
        return await run_in_threadpool(curator.run_draft, _paths(), run_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.post("/runs/{run_id}/redraft", response_model=ResearchResponse)
async def redraft_run(run_id: str, body: RedraftRequest) -> ResearchResponse:
    """A new run of the same trait from this run's saved responses (no new
    searches), drafted by the chosen model; every model reads the same input.
    The trait's draft in the drafts folder is kept; "use" replaces it."""
    paths = _paths()
    try:
        folder = curator.run_path(paths, run_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error
    try:
        saved = curator.read_run(folder)
    except (OSError, ValueError) as error:
        raise HTTPException(
            422, f"run {run_id} cannot be redrafted: its run.json is unreadable"
        ) from error
    if run_id in RUNNING:  # its inputs.json may not be complete yet
        raise HTTPException(
            409, f"run {run_id} is still running; redraft it once it is done"
        )
    if not curator.run_researched(folder, saved):
        # Cancelled or failed during the searches: a redraft would read no
        # papers and could still write a draft.
        raise HTTPException(
            409,
            f"run {run_id} cannot be redrafted: its searches did not finish; "
            "start a new run",
        )
    llm = _client(body.model_id)
    _refuse_a_second_local_draft(llm)
    try:
        record = await run_in_threadpool(
            holding_local_model,
            llm,
            partial(
                resume,
                folder,
                llm=llm,
                llm_cache_dir=paths.cache_dir.parent / "llm",
                seeds_path=seeds_path(),
                runs_dir=paths.runs_dir,
                drafts_dir=paths.drafts_dir,
                cache_dir=paths.cache_dir,
                overwrite=False,
                keep="finished",
            ),
        )
    except LocalModelBusy as error:  # taken between the check and the start
        raise HTTPException(409, str(error)) from error
    except ReplayError as error:  # no saved inputs, or a changed response file
        raise HTTPException(
            422, f"run {run_id} cannot be redrafted: {error}"
        ) from error
    return _response(record, paths)


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(run_id: str) -> None:
    try:
        await run_in_threadpool(curator.delete_run, _paths(), run_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error


@router.post("/runs/{run_id}/use", response_model=EntrySummary)
async def use_run_draft(run_id: str) -> EntrySummary:
    try:
        return await run_in_threadpool(curator.use_run_draft, _paths(), run_id)
    except curator.CuratorError as error:
        raise _http_error(error) from error


# -- seeds: the form, discovery and the curator's accepted suggestions ----------


PALINDROMIC_NOTE = (
    "an A/T or C/G site reads the same on both strands: check this allele against dbSNP"
)
refsnp_fetch: Fetch = default_fetch  # tests replace it with a fake


def refsnp_info(rsid: str, cache_dir: Path) -> RefSnpInfo:
    """The marker as dbSNP lists it and, for each letter that is on the pair
    it would give, that pair and its three genotypes, fewest copies first. A
    letter read as a complement (a reverse-strand report) is not offered."""
    marker = refsnp.resolve(rsid, cache_dir=cache_dir, fetch=refsnp_fetch)
    choices = []
    for letter in marker.alleles:
        try:
            pair, _ = studied_alleles(marker, letter)
        except ValueError:
            continue
        if letter not in pair:
            continue
        genotypes = sorted(all_genotypes(pair), key=lambda g: (g.count(letter), g))
        warning = PALINDROMIC_NOTE if palindromic_warning(rsid, pair) else None
        choices.append(
            AlleleChoice(
                allele=letter, pair=list(pair), genotypes=genotypes, warning=warning
            )
        )
    return RefSnpInfo(
        rsid=marker.rsid,
        gene=marker.gene,
        reference_allele=marker.reference_allele,
        alleles=list(marker.alleles),
        choices=choices,
        url=marker.url,
        warnings=marker.warnings,
    )


@router.get("/refsnp/{rsid}", response_model=RefSnpInfo)
async def read_refsnp(rsid: str) -> RefSnpInfo:
    """dbSNP's gene and alleles for the seed form; cached like a run's."""
    try:
        return await run_in_threadpool(refsnp_info, rsid, _paths().cache_dir)
    except refsnp.RefSnpUnavailable as error:
        raise HTTPException(502, f"dbSNP is busy or down: {error}") from error
    except refsnp.ResolveError as error:
        raise HTTPException(404, str(error)) from error
    except OSError as error:
        raise HTTPException(502, f"dbSNP could not be reached: {error}") from error


@router.get("/seeds", response_model=list[Seed])
async def list_seeds() -> list[Seed]:
    return await run_in_threadpool(load_seeds, seeds_path())


@router.get("/seeds/{trait_id}", response_model=Seed)
async def read_seed(trait_id: str) -> Seed:
    seeds = await run_in_threadpool(load_seeds, seeds_path())
    seed = next((s for s in seeds if s.trait_id == trait_id), None)
    if seed is None:
        raise HTTPException(404, f"no seed {trait_id!r}")
    return seed


@router.post("/discover", response_model=DiscoverResponse)
async def discover(body: DiscoverRequest) -> DiscoverResponse:
    """Run the searches for the form's seed and return suggestions. No model,
    no draft and no change to the seeds file; the run folder is removed again
    (a discovery is not a run of the trait)."""
    paths = _paths()
    record = await run_in_threadpool(
        research,
        body.seed.name,
        seed=body.seed,
        runs_dir=paths.runs_dir,
        drafts_dir=paths.drafts_dir,
        cache_dir=paths.cache_dir,
        use_llm=False,
        limit=body.limit,
        discover=True,
        keep="none",
    )
    return DiscoverResponse(run=record)


@router.put("/seeds/{trait_id}", response_model=Seed)
async def put_seed(trait_id: str, body: SaveSeedRequest) -> Seed:
    """Save the form's seed with the ticked suggestions added."""
    if body.seed.trait_id != trait_id:
        raise HTTPException(422, "the seed's trait_id does not match the URL")
    try:
        seed = apply_suggestions(body.seed, body.accepted)
        await run_in_threadpool(save_seed, seed, seeds_path())
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return seed
