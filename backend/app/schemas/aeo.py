from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


AEO_CRITERION_WEIGHTS = {
    "aeo.heading_structure": 20,
    "aeo.question_like_content": 20,
    "aeo.content_depth": 20,
    "aeo.faq_signal": 20,
    "aeo.question_answer_structure": 5,
    "aeo.structured_data": 5,
    "aeo.freshness": 5,
}

AEO_CRITERION_IDS = Literal[
    "aeo.heading_structure",
    "aeo.question_like_content",
    "aeo.content_depth",
    "aeo.faq_signal",
    "aeo.question_answer_structure",
    "aeo.structured_data",
    "aeo.freshness",
]
AEOState = Literal["pass", "fail", "unavailable"]


class CriterionEvidence(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str = Field(min_length=1)
    observed: str = Field(min_length=1)
    expected: str | None = None


class AEOCriterionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criterion_id: AEO_CRITERION_IDS
    weight: int = Field(gt=0)
    state: AEOState
    evidence: list[CriterionEvidence] = Field(default_factory=list)
    unavailable_reason: str | None = None

    @model_validator(mode="after")
    def validate_evidence_state(self) -> "AEOCriterionResult":
        expected_weight = AEO_CRITERION_WEIGHTS[self.criterion_id]
        if self.weight != expected_weight:
            raise ValueError(
                f"{self.criterion_id} must have weight {expected_weight}."
            )

        if self.state == "unavailable":
            if not self.unavailable_reason or self.evidence:
                raise ValueError(
                    "Unavailable criteria require a reason and cannot claim evidence."
                )
        elif not self.evidence or self.unavailable_reason is not None:
            raise ValueError(
                "Evaluated criteria require evidence and cannot have an unavailable reason."
            )

        return self


class AEOResult(BaseModel):
    """AEO result contract; legacy score and issue strings remain unchanged."""

    aeo_score: int = Field(default=0, ge=0, le=100)
    issues: list[str] = Field(default_factory=list)

    # None means the coverage-aware analysis has not been produced.
    aeo_criteria: list[AEOCriterionResult] = Field(default_factory=list)
    aeo_readiness_score: float | None = Field(default=None, ge=0, le=100)
    aeo_evidence_coverage: float | None = Field(default=None, ge=0, le=100)
    aeo_coverage_adjusted_score: float | None = Field(default=None, ge=0, le=100)

    structured_data_ok: bool | None = None
    schema_types_found: list[str] = Field(default_factory=list)
    qa_structure_ok: bool | None = None
    freshness_signals_ok: bool | None = None