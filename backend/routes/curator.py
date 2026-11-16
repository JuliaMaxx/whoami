"""Curator routes, mounted only when ``WHOAMI_CURATOR=1``: list, read, save and
approve entries, and run the research pipeline for one trait."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from backend.models.api import (
    ApproveRequest,
    ApproveResponse,
    CatalogName,
    CatalogStatus,
    CuratorStatus,
    EntryDetail,
    EntryLocation,
    EntrySummary,
    ResearchRequest,
    ResearchResponse,
    SaveEntryRequest,
)
from backend.services import curator
from backend.services.catalog import Catalog, load_catalog
from backend.services.research.llm import LLMClient, LLMConfig
from backend.services.research.run import research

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
    config = LLMConfig.from_env()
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
        llm_base_url=config.base_url,
        llm_model=config.model,
    )


@router.get("/entries", response_model=list[EntrySummary])
async def list_entries() -> list[EntrySummary]:
    return await run_in_threadpool(curator.list_entries, _paths())


def _http_error(error: curator.CuratorError) -> HTTPException:
    if isinstance(error, curator.EntryNotFound):
        return HTTPException(404, str(error))
    if isinstance(error, (curator.ApprovalConflict, curator.EntryChanged)):
        return HTTPException(409, str(error))
    return HTTPException(422, str(error))


def _reload_catalog(request: Request, name: CatalogName, root: Path) -> None:
    """The served catalog picks up a written file without a restart."""
    _catalogs(request)  # 503 when the app has not started
    request.state.catalogs[name] = load_catalog(name, root)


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
    """Synchronous on purpose: a curator starts it and waits for the draft."""
    paths = _paths()
    llm = LLMClient(LLMConfig.from_env()) if body.use_llm else None
    try:
        record = await run_in_threadpool(
            research,
            body.trait,
            runs_dir=paths.runs_dir,
            drafts_dir=paths.drafts_dir,
            cache_dir=paths.cache_dir,
            llm_cache_dir=paths.cache_dir.parent / "llm",
            llm=llm,
            use_llm=body.use_llm,
            limit=body.limit,
            overwrite=body.overwrite,
        )
    except FileExistsError as error:
        raise HTTPException(
            409, f"a run folder of that name already exists; try again ({error})"
        ) from error
    if record.error or not record.draft_path:
        return ResearchResponse(run=record, draft=None, message="No draft was written.")
    written = Path(record.draft_path)
    if not _inside(written, paths.drafts_dir):
        # The drafts folder already had this trait and overwrite was off: the
        # new draft only exists in the run folder.
        return ResearchResponse(
            run=record,
            draft=None,
            message=(
                f"drafts/{record.trait_id}.json already existed and was kept; the "
                f"new draft is {written}"
            ),
        )
    try:
        draft = curator.get_entry(paths, "drafts", record.trait_id).summary
    except curator.CuratorError as error:
        return ResearchResponse(run=record, draft=None, message=str(error))
    return ResearchResponse(run=record, draft=draft)
