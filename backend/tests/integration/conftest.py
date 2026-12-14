"""Public route tests use one reviewed trait, independent of catalog growth."""

import shutil
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.services.catalog import CATALOG_ROOT


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    root = tmp_path_factory.mktemp("public_catalog")
    (root / "manual").mkdir()
    (root / "pipeline").mkdir()
    shutil.copy(
        CATALOG_ROOT / "manual" / "alcohol_flush.json",
        root / "manual" / "alcohol_flush.json",
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("WHOAMI_CATALOG_ROOT", str(root))
        with TestClient(
            create_app(curator=False), raise_server_exceptions=False
        ) as active:
            yield active
