from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.aeo import CriterionEvidence
from app.schemas.seo import SEORuleId


CorrectableSEORuleId = Literal[
    "seo.title_present",
    "seo.meta_description_present",
    "seo.h1_present",
]
CorrectionOperation = Literal[
    "set_title",
    "set_meta_description",
    "insert_h1",
]
VerificationStatus = Literal["verified", "rejected", "unverifiable"]
AIStatus = Literal["not_configured", "generated", "failed", "invalid_response"]

_OPERATION_BY_RULE: dict[str, str] = {
    "seo.title_present": "set_title",
    "seo.meta_description_present": "set_meta_description",
    "seo.h1_present": "insert_h1",
}
_MAX_VALUE_LENGTH: dict[str, int] = {
    "set_title": 200,
    "set_meta_description": 500,
    "insert_h1": 300,
}


class CorrectiveAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_rule_id: CorrectableSEORuleId
    operation: CorrectionOperation
    value: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_action(self) -> "CorrectiveAction":
        expected_operation = _OPERATION_BY_RULE[self.target_rule_id]
        if self.operation != expected_operation:
            raise ValueError(
                f"{self.target_rule_id} only supports {expected_operation}."
            )

        if len(self.value) > _MAX_VALUE_LENGTH[self.operation]:
            raise ValueError(
                f"{self.operation} value exceeds "
                f"{_MAX_VALUE_LENGTH[self.operation]} characters."
            )

        if "<" in self.value or ">" in self.value:
            raise ValueError("Corrective-action values must be plain text.")
        if any(ord(character) < 32 for character in self.value):
            raise ValueError("Corrective-action values cannot contain control characters.")

        return self


class CorrectionVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_rule_id: SEORuleId
    status: VerificationStatus
    corrective_action: CorrectiveAction | None = None
    before_score: int = Field(ge=0, le=100)
    simulated_after_score: int | None = Field(default=None, ge=0, le=100)
    target_resolved: bool | None = None
    regressions: list[str] = Field(default_factory=list)
    evidence: list[CriterionEvidence] = Field(default_factory=list)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_verified_result(self) -> "CorrectionVerification":
        if (
            self.corrective_action is not None
            and self.corrective_action.target_rule_id != self.target_rule_id
        ):
            raise ValueError(
                "Corrective-action and verification target rule IDs must match."
            )

        if self.status != "verified" and not self.reason:
            raise ValueError(
                "Rejected and unverifiable results require a reason."
            )

        if self.status == "verified" and (
            self.corrective_action is None
            or self.simulated_after_score is None
            or self.target_resolved is not True
            or self.regressions
        ):
            raise ValueError(
                "Verified results require a corrective action, a resolved target, "
                "an after-score, and no regressions."
            )
        return self
