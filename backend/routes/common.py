"""Shared request helpers: which catalog to read and how to read an upload."""

from typing import Annotated, cast

from fastapi import Depends, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from backend.models.api import CatalogName
from backend.services.catalog import Catalog
from backend.services.ingest import Upload, decode_upload, read_upload


def get_catalog(
    request: Request, catalog: CatalogName = Query(default="pipeline")
) -> Catalog:
    catalogs = getattr(request.state, "catalogs", None)
    if catalogs is None:
        raise HTTPException(503, "Catalogs have not been loaded")
    return cast(Catalog, catalogs[catalog])


ActiveCatalog = Annotated[Catalog, Depends(get_catalog)]


async def read_dna_upload(file: UploadFile) -> Upload:
    try:
        lines = decode_upload(await file.read())
    except UnicodeDecodeError as error:
        raise HTTPException(
            415, "Unsupported DNA encoding; expected UTF-8 text"
        ) from error
    try:
        return await run_in_threadpool(read_upload, lines)
    except ValueError as error:
        raise HTTPException(415, str(error)) from error


DnaUpload = Annotated[Upload, Depends(read_dna_upload)]
