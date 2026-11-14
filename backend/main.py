import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routes import router
from backend.services.catalog import CATALOG_ROOT, load_catalogs


def catalog_root() -> Path:
    """Tests and local experiments can point the app at another catalog folder."""
    override = os.environ.get("WHOAMI_CATALOG_ROOT")
    return Path(override).resolve() if override else CATALOG_ROOT


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[dict[str, object], None]:
    # Both catalogs are read once; every request picks one with ?catalog=.
    yield {"catalogs": load_catalogs(catalog_root())}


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
