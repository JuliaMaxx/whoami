"""Genotype of the primary marker -> one reviewed outcome. Nothing is scored."""

from backend.models.api import (
    Agreement,
    MarkerAnalysis,
    MarkerRole,
    MarkerStatus,
    MarkerStatusItem,
    OutcomeContent,
    SectionView,
    TraitAnalysisMetrics,
    TraitAnalysisSummary,
    UploadSummary,
)
from backend.models.trait import (
    EDUCATIONAL,
    UNAVAILABLE,
    DecisionTable,
    Marker,
    TraitEntry,
    evidence_note,
)
from backend.services.ingest import MarkerObservation, Upload, observe

STATUS_EXPLANATIONS: dict[MarkerStatus, str] = {
    "found": "Your file contains a usable call for this marker.",
    "missing": "This marker is not present in your uploaded file.",
    "no_call": "Your file lists this marker without a genotype call.",
    "partial": "Your file has an incomplete call for this marker.",
    "conflicting": "Your file lists this marker more than once with different calls.",
    "unsupported": "The call for this marker is outside what this trait can read.",
    "build_mismatch": "The position in your file does not match this marker on "
    "GRCh37 or GRCh38.",
}


def evaluate(entry: TraitEntry, upload: Upload) -> TraitAnalysisMetrics:
    observations = {marker.rsid: observe(upload, marker) for marker in entry.markers}
    interpretation = entry.interpretation
    reason: str | None = None
    if isinstance(interpretation, DecisionTable):
        primary = observations[interpretation.primary_marker]
        if primary.status == "found" and primary.genotype is not None:
            outcome_key = interpretation.outcome_for(primary.genotype) or UNAVAILABLE
        else:
            outcome_key = UNAVAILABLE
            reason = primary.status
    else:
        outcome_key = EDUCATIONAL
    outcome = interpretation.outcomes[outcome_key]
    markers = [
        _marker_analysis(entry, marker, observations[marker.rsid], outcome_key)
        for marker in entry.markers
    ]
    return TraitAnalysisMetrics(
        outcome=outcome_key,
        tone=outcome.tone,
        result_content=OutcomeContent(**outcome.model_dump(exclude={"finding_ids"})),
        unavailable_reason=reason,
        markers=markers,
        markers_found=sum(item.status == "found" for item in markers),
        markers_total=len(markers),
        evidence_note=evidence_note(entry),
        result_explanation=_explanation(entry, markers, outcome_key),
        upload=upload_summary(upload),
    )


def analysis_summary(
    entry: TraitEntry, analysis: TraitAnalysisMetrics
) -> TraitAnalysisSummary:
    """The trait's card on the analysis page."""
    return TraitAnalysisSummary(
        trait_id=entry.id,
        name=entry.name,
        category=entry.category,
        description=entry.texts.description,
        evidence_level=entry.evidence_level,
        evidence_note=evidence_note(entry),
        outcome=analysis.outcome,
        tone=analysis.tone,
        outcome_label=analysis.result_content.label,
        result_badge_tooltip=analysis.result_content.card_tooltip,
        marker_statuses=[
            MarkerStatusItem(rsid=item.rsid, status=item.status)
            for item in analysis.markers
        ],
        markers_found=analysis.markers_found,
        markers_total=analysis.markers_total,
    )


def upload_summary(upload: Upload) -> UploadSummary:
    """How the file was read: format, rows, and the lines that were not."""
    return UploadSummary(
        provider=upload.provider,
        provider_label=upload.provider_label,
        rows_read=upload.rows_read,
        lines_skipped=upload.lines_skipped,
        diagnostics=upload.diagnostics,
    )


def _marker_analysis(
    entry: TraitEntry, marker: Marker, seen: MarkerObservation, outcome_key: str
) -> MarkerAnalysis:
    role: MarkerRole = "primary" if marker is entry.primary_marker else "context"
    meaning = marker.meaning(seen.genotype) if seen.genotype else None
    agreement: Agreement | None = None
    if (
        role == "context"
        and meaning is not None
        and meaning.outcome is not None
        and outcome_key not in (UNAVAILABLE, EDUCATIONAL)
    ):
        agreement = "agrees" if meaning.outcome == outcome_key else "disagrees"
    explanation = STATUS_EXPLANATIONS[seen.status]
    if seen.status != "found":
        explanation += " " + seen.note
    return MarkerAnalysis(
        rsid=marker.rsid,
        gene=marker.gene,
        role=role,
        status=seen.status,
        status_explanation=explanation,
        genotype=seen.genotype,
        genome_build=seen.genome_build,
        meaning=meaning.meaning if meaning else None,
        effect=meaning.effect if meaning else None,
        agreement=agreement,
    )


def _explanation(
    entry: TraitEntry, markers: list[MarkerAnalysis], outcome_key: str
) -> list[SectionView]:
    interpretation = entry.interpretation
    if not isinstance(interpretation, DecisionTable):
        return [
            SectionView(
                title="Educational trait",
                body="This trait is explained for learning only. The included research "
                "does not support deriving a personal outcome from a genotype, so no "
                "marker is interpreted.",
            )
        ]
    primary = next(item for item in markers if item.role == "primary")
    sections = [
        SectionView(
            title="Primary marker",
            body=f"{primary.rsid} ({primary.gene}) decides the outcome. "
            + primary.status_explanation,
        )
    ]
    if outcome_key == UNAVAILABLE:
        sections.append(
            SectionView(
                title="Outcome",
                body="Without a usable call for the primary marker, the reviewed "
                "'unavailable' wording is shown instead of a guess.",
            )
        )
    else:
        sections.append(
            SectionView(
                title="Decision table",
                body=f"Genotype {primary.genotype} maps to the outcome "
                f"'{interpretation.outcomes[outcome_key].label}' in this trait's "
                "reviewed table. No score or probability is computed.",
            )
        )
    context = [item for item in markers if item.role == "context"]
    if context:
        parts = []
        for item in context:
            if item.status != "found":
                parts.append(
                    f"{item.rsid} was not usable ({item.status.replace('_', ' ')})."
                )
            elif item.agreement:
                parts.append(
                    f"{item.rsid} ({item.genotype}) {item.agreement} with the outcome."
                )
            else:
                parts.append(
                    f"{item.rsid} ({item.genotype}) was found and is shown as context."
                )
        sections.append(
            SectionView(
                title="Context markers",
                body="Context markers never change the outcome. " + " ".join(parts),
            )
        )
    return sections
