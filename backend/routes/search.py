from fastapi import APIRouter, Query

from backend.models.api import SearchResponse
from backend.models.common import EvidenceLevel, TraitCategory
from backend.services.catalog import search as search_catalog

from .common import ActiveCatalog

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/", response_model=SearchResponse)
async def search(
    catalog: ActiveCatalog,
    q: str = Query(default="", max_length=80),
    category: TraitCategory | None = Query(default=None),
    evidence_level: EvidenceLevel | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=20),
) -> SearchResponse:
    return search_catalog(catalog, q, category, evidence_level, limit)
