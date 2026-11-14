from fastapi import APIRouter, HTTPException

from backend.models.api import RsidCatalogItem, RsidDetail
from backend.services.catalog import rsid_detail, rsid_items

from .common import ActiveCatalog

router = APIRouter(prefix="/rsids", tags=["rsids"])


@router.get("/", response_model=list[RsidCatalogItem])
async def read_rsids(catalog: ActiveCatalog) -> list[RsidCatalogItem]:
    return rsid_items(catalog)


@router.get("/{rsid}", response_model=RsidDetail)
async def read_rsid(rsid: str, catalog: ActiveCatalog) -> RsidDetail:
    detail = rsid_detail(catalog, rsid)
    if detail is None:
        raise HTTPException(status_code=404, detail="rsID not found")
    return detail
