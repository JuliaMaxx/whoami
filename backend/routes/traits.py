from fastapi import APIRouter, HTTPException

from backend.models.api import (
    TraitAnalysisDetail,
    TraitCatalogDetail,
    TraitCatalogSummary,
    UploadError,
)
from backend.services.catalog import trait_detail, trait_summary
from backend.services.evaluator import evaluate

from .common import ActiveCatalog, DnaUpload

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
    responses={415: {"model": UploadError, "description": "Unsupported DNA upload"}},
)
async def evaluate_trait(
    trait_id: str, catalog: ActiveCatalog, upload: DnaUpload
) -> TraitAnalysisDetail:
    entry = catalog.traits.get(trait_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Trait not found")
    return TraitAnalysisDetail(
        trait=trait_detail(entry), analysis=evaluate(entry, upload)
    )
