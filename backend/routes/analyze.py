from fastapi import APIRouter

from backend.models.api import AnalysisResponse, UploadError
from backend.services.evaluator import analysis_summary, evaluate, upload_summary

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
    summaries = [
        analysis_summary(entry, evaluate(entry, upload))
        for entry in catalog.traits.values()
    ]
    return AnalysisResponse(upload=upload_summary(upload), traits=summaries)
