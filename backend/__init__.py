"""``backend.app`` is resolved on first use, so ``python -m backend.services.curator``
does not import the app (and through its routes the curator module itself) before
running that module as ``__main__``."""

from typing import Any

__all__ = ["app"]


def __getattr__(name: str) -> Any:
    if name == "app":
        from .main import app

        return app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
