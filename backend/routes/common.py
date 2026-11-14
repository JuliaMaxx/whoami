"""Shared request helpers: which catalog to read and how to read an upload."""

from typing import Annotated, cast

from fastapi import Depends, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from backend.models.api import CatalogName
from backend.services.catalog import Catalog
from backend.services.ingest import Upload, decode_upload, read_upload

# Consumer array exports are 15 to 30 MB; anything far above that is not one.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024


def get_catalog(
    request: Request, catalog: CatalogName = Query(default="pipeline")
) -> Catalog:
    catalogs = getattr(request.state, "catalogs", None)
    if catalogs is None:
        raise HTTPException(503, "Catalogs have not been loaded")
    return cast(Catalog, catalogs[catalog])


ActiveCatalog = Annotated[Catalog, Depends(get_catalog)]


def _parse(data: bytes) -> Upload:
    return read_upload(decode_upload(data))


async def read_dna_upload(file: UploadFile) -> Upload:
    too_large = HTTPException(
        413, f"The upload is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
    )
    if file.size is not None and file.size > MAX_UPLOAD_BYTES:
        raise too_large
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise too_large
    try:
        # Decoding and parsing a 20 MB file takes seconds; keep the loop free.
        return await run_in_threadpool(_parse, data)
    except UnicodeDecodeError as error:
        raise HTTPException(
            415, "Unsupported DNA encoding; expected UTF-8 text"
        ) from error
    except ValueError as error:
        raise HTTPException(415, str(error)) from error


DnaUpload = Annotated[Upload, Depends(read_dna_upload)]
