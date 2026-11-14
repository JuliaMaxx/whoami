"""Curator routes, mounted only when ``WHOAMI_CURATOR=1``: list, read, save and
approve entries, and run the research pipeline for one trait."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from backend.models.api import (
    ApproveRequest,
    ApproveResponse,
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


@router.get("/entries/{location}/{trait_id}", response_model=EntryDetail)
async def read_entry(location: EntryLocation, trait_id: str) -> EntryDetail:
    try:
        return await run_in_threadpool(curator.get_entry, _paths(), location, trait_id)
    except curator.CuratorError as error:
        raise HTTPException(404, str(error)) from error


@router.put("/entries/{location}/{trait_id}", response_model=EntryDetail)
async def save_entry(
    location: EntryLocation, trait_id: str, body: SaveEntryRequest
) -> EntryDetail:
    try:
        return await run_in_threadpool(
            curator.save_entry, _paths(), location, trait_id, body.entry
        )
    except curator.CuratorError as error:
        raise HTTPException(404, str(error)) from error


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
        )
    except curator.CuratorError as error:
        status = 409 if "automatic checks" in str(error) else 404
        raise HTTPException(status, str(error)) from error
    # The served catalog picks the entry up without a restart.
    _catalogs(request)  # 503 when the app has not started
    request.state.catalogs[body.catalog] = load_catalog(
        body.catalog, paths.catalog_root
    )
    return ApproveResponse(summary=summary, path=str(path), approved_sha256=digest)


@router.post("/research", response_model=ResearchResponse)
async def run_research(body: ResearchRequest) -> ResearchResponse:
    """Synchronous on purpose: a curator starts it and waits for the draft."""
    paths = _paths()
    llm = LLMClient(LLMConfig.from_env()) if body.use_llm else None
    record = await run_in_threadpool(
        research,
        body.trait,
        drafts_dir=paths.drafts_dir,
        cache_dir=paths.cache_dir,
        llm=llm,
        use_llm=body.use_llm,
        limit=body.limit,
        overwrite=body.overwrite,
    )
    draft = None
    if record.draft_path and not record.error:
        try:
            draft = curator.get_entry(paths, "drafts", record.trait_id).summary
        except curator.CuratorError:
            draft = None
    return ResearchResponse(run=record, draft=draft)
