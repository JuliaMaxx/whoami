from fastapi import APIRouter, HTTPException, UploadFile

from backend.models.api import (
    TraitAnalysisDetail,
    TraitCatalogDetail,
    TraitCatalogSummary,
    UploadError,
)
from backend.services.catalog import trait_detail, trait_summary
from backend.services.evaluator import evaluate

from .common import ActiveCatalog, read_dna_upload

router = APIRouter(prefix="/traits", tags=["traits"])


@router.get("/", response_model=list[TraitCatalogSummary])
async def read_traits(catalog: ActiveCatalog) -> list[TraitCatalogSummary]:
    return [trait_summary(entry) for entry in catalog.traits.values()]


@router.get("/{trait_id}", response_model=TraitCatalogDetail)
async def read_trait(trait_id: str, catalog: ActiveCatalog) -> TraitCatalogDetail:
    entry = catalog.traits.get(trait_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Trait not found")
    return trait_detail(entry)


@router.post(
    "/{trait_id}/evaluate",
    response_model=TraitAnalysisDetail,
    responses={
        413: {"model": UploadError, "description": "Upload too large"},
        415: {"model": UploadError, "description": "Unsupported DNA upload"},
    },
)
async def evaluate_trait(
    trait_id: str, catalog: ActiveCatalog, file: UploadFile
) -> TraitAnalysisDetail:
    entry = catalog.traits.get(trait_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Trait not found")
    # The trait is checked first so an unknown id never costs a file parse.
    upload = await read_dna_upload(file)
    return TraitAnalysisDetail(
        trait=trait_detail(entry), analysis=evaluate(entry, upload)
    )
