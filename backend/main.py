import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routes import router
from backend.routes.curator import router as curator_router
from backend.services.catalog import CATALOG_ROOT, load_catalogs

# Uvicorn configures only its own loggers; this makes the catalog summary and the
# loader's "skipped" warnings visible on the console.
logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")
logger = logging.getLogger(__name__)


def catalog_root() -> Path:
    """Tests and local experiments can point the app at another catalog folder."""
    override = os.environ.get("WHOAMI_CATALOG_ROOT")
    return Path(override).resolve() if override else CATALOG_ROOT


def curator_enabled() -> bool:
    """The curator routes edit files on disk, so they are opt-in per process."""
    return os.environ.get("WHOAMI_CURATOR") == "1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[dict[str, object], None]:
    # Both catalogs are read once; every request picks one with ?catalog=.
    catalogs = load_catalogs(catalog_root())
    for catalog in catalogs.values():
        logger.info(
            "%s catalog: %d approved traits, %d files skipped",
            catalog.name,
            len(catalog.traits),
            len(catalog.skipped),
        )
    yield {"catalogs": catalogs}


def create_app(curator: bool | None = None) -> FastAPI:
    """The public app, plus the curator routes when asked for (or WHOAMI_CURATOR=1)."""
    app = FastAPI(title="Genomic Trait Visualizer", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:5174",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    if curator if curator is not None else curator_enabled():
        app.include_router(curator_router)
    return app


app = create_app()
