"""The parser models. The trait entry schema lives in ``backend.models.trait``
and the API response models in ``backend.models.api``."""

from .analysis import ParseResult, Variant

__all__ = ["ParseResult", "Variant"]
