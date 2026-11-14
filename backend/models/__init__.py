"""Shared parser models and the legacy catalog models.

The public API models live in ``backend.models.api`` and the trait entry schema in
``backend.models.trait``; the legacy response models are only reachable through
``backend.models.legacy_api`` until the old engine is deleted."""

from .analysis import (
    ContributionDirection,
    EvaluatedRule,
    ParseResult,
    TraitEvaluation,
    Variant,
)
from .catalog import (
    ContentSection,
    CuratedTraitRule,
    GenotypeInterpretation,
    TraitCatalog,
    TraitDefinition,
    TraitResultByOutcome,
    TraitResultContent,
    TraitSource,
)
from .common import AnalysisOutcome, EvidenceLevel, SearchResultKind, TraitCategory

__all__ = [
    "AnalysisOutcome",
    "ContentSection",
    "ContributionDirection",
    "CuratedTraitRule",
    "EvaluatedRule",
    "EvidenceLevel",
    "GenotypeInterpretation",
    "ParseResult",
    "SearchResultKind",
    "TraitCatalog",
    "TraitCategory",
    "TraitDefinition",
    "TraitEvaluation",
    "TraitResultContent",
    "TraitResultByOutcome",
    "TraitSource",
    "Variant",
]
