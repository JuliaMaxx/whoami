from fastapi import APIRouter

from backend.models.api import (
    AnalysisResponse,
    MarkerStatusItem,
    TraitAnalysisSummary,
    UploadError,
)
from backend.models.trait import evidence_note
from backend.services.evaluator import evaluate, upload_summary

from .common import ActiveCatalog, DnaUpload

router = APIRouter(prefix="/analyze", tags=["analyze"])


@router.post(
    "/",
    response_model=AnalysisResponse,
    responses={
        413: {"model": UploadError, "description": "Upload too large"},
        415: {"model": UploadError, "description": "Unsupported DNA upload"},
    },
)
async def analyze_dna(catalog: ActiveCatalog, upload: DnaUpload) -> AnalysisResponse:
    summaries = []
    for entry in catalog.traits.values():
        analysis = evaluate(entry, upload)
        summaries.append(
            TraitAnalysisSummary(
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
        )
    return AnalysisResponse(upload=upload_summary(upload), traits=summaries)
