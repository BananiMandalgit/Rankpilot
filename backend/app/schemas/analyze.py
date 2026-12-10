from pydantic import BaseModel, Field, HttpUrl

from app.schemas.aeo import AEOCriterionResult
from app.schemas.seo import SEORuleResult
from app.schemas.verification import AIStatus, CorrectionVerification


class AnalyzeRequest(BaseModel):
    url: HttpUrl


class AnalyzeResponse(BaseModel):
    url: HttpUrl
    seo_score: int = 0
    aeo_score: int = 0
    issues: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)

    # Additive fields: empty lists or None mean no new analysis was produced.
    aeo_criteria: list[AEOCriterionResult] = Field(default_factory=list)
    aeo_readiness_score: float | None = Field(default=None, ge=0, le=100)
    aeo_evidence_coverage: float | None = Field(default=None, ge=0, le=100)
    aeo_coverage_adjusted_score: float | None = Field(default=None, ge=0, le=100)
    seo_rule_results: list[SEORuleResult] = Field(default_factory=list)
    correction_verifications: list[CorrectionVerification] = Field(
        default_factory=list
    )
    ai_status: AIStatus | None = None
