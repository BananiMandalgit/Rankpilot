import pytest
from pydantic import ValidationError

from app.schemas.aeo import (
    AEO_CRITERION_WEIGHTS,
    AEOResult,
    AEOCriterionResult,
    CriterionEvidence,
)
from app.schemas.analyze import AnalyzeResponse
from app.schemas.seo import SEORuleResult
from app.schemas.verification import CorrectiveAction, CorrectionVerification


def evidence(observed: str = "0 elements found") -> list[CriterionEvidence]:
    return [
        CriterionEvidence(
            source="crawler",
            observed=observed,
            expected="At least one element",
        )
    ]


def test_aeo_criterion_ids_and_weights_are_fixed() -> None:
    assert sum(AEO_CRITERION_WEIGHTS.values()) == 95
    result = AEOCriterionResult(
        criterion_id="aeo.heading_structure",
        weight=20,
        state="fail",
        evidence=evidence(),
    )

    assert result.state == "fail"
    assert result.weight == 20


def test_aeo_unavailable_requires_reason_and_does_not_claim_evidence() -> None:
    result = AEOCriterionResult(
        criterion_id="aeo.structured_data",
        weight=5,
        state="unavailable",
        unavailable_reason="Raw HTML could not be extracted.",
    )
    assert result.evidence == []

    with pytest.raises(ValidationError):
        AEOCriterionResult(
            criterion_id="aeo.structured_data",
            weight=5,
            state="unavailable",
        )


def test_aeo_absent_element_can_be_a_failure_with_evidence() -> None:
    result = AEOCriterionResult(
        criterion_id="aeo.heading_structure",
        weight=20,
        state="fail",
        evidence=evidence("Page extraction succeeded; no qualifying headings found."),
    )
    assert result.state == "fail"


def test_aeo_lists_use_independent_defaults_and_percentages_are_floats() -> None:
    first = AEOResult(aeo_readiness_score=50.0, aeo_evidence_coverage=25.0)
    second = AEOResult()
    first.issues.append("one")

    assert second.issues == []
    assert type(first.aeo_readiness_score) is float


@pytest.mark.parametrize(
    ("target_rule_id", "operation", "value"),
    [
        ("seo.title_present", "set_title", "A useful title"),
        ("seo.meta_description_present", "set_meta_description", "A description"),
        ("seo.h1_present", "insert_h1", "A page heading"),
    ],
)
def test_corrective_action_accepts_only_supported_rule_operation_pairs(
    target_rule_id: str, operation: str, value: str
) -> None:
    action = CorrectiveAction(
        target_rule_id=target_rule_id,
        operation=operation,
        value=value,
    )
    assert action.value == value


def test_corrective_action_rejects_mismatched_operation() -> None:
    with pytest.raises(ValidationError):
        CorrectiveAction(
            target_rule_id="seo.title_present",
            operation="insert_h1",
            value="A heading",
        )


@pytest.mark.parametrize(
    ("operation", "value"),
    [
        ("set_title", "x" * 201),
        ("set_meta_description", "x" * 501),
        ("insert_h1", "x" * 301),
        ("set_title", " <script>alert(1)</script> "),
        ("set_title", "   "),
    ],
)
def test_corrective_action_rejects_unsafe_or_oversized_values(
    operation: str, value: str
) -> None:
    target_by_operation = {
        "set_title": "seo.title_present",
        "set_meta_description": "seo.meta_description_present",
        "insert_h1": "seo.h1_present",
    }
    with pytest.raises(ValidationError):
        CorrectiveAction(
            target_rule_id=target_by_operation[operation],
            operation=operation,
            value=value,
        )


def test_verification_result_supports_unverifiable_without_fake_after_score() -> None:
    result = CorrectionVerification(
        target_rule_id="seo.title_present",
        status="unverifiable",
        before_score=80,
        reason="Source HTML is unavailable.",
    )

    assert result.simulated_after_score is None
    assert result.regressions == []


def test_rejected_and_unverifiable_results_require_reasons() -> None:
    with pytest.raises(ValidationError):
        CorrectionVerification(
            target_rule_id="seo.title_present",
            status="rejected",
            before_score=80,
        )


def test_verified_result_requires_target_resolution_and_no_regressions() -> None:
    action = CorrectiveAction(
        target_rule_id="seo.title_present",
        operation="set_title",
        value="A page title",
    )

    with pytest.raises(ValidationError):
        CorrectionVerification(
            target_rule_id="seo.title_present",
            status="verified",
            corrective_action=action,
            before_score=80,
            simulated_after_score=100,
            target_resolved=True,
            regressions=["seo.content_length"],
        )


def test_verification_rejects_action_for_a_different_target_rule() -> None:
    action = CorrectiveAction(
        target_rule_id="seo.title_present",
        operation="set_title",
        value="A page title",
    )
    with pytest.raises(ValidationError):
        CorrectionVerification(
            target_rule_id="seo.h1_present",
            status="rejected",
            corrective_action=action,
            before_score=80,
            reason="The action targets a different rule.",
        )


def test_analyze_response_keeps_legacy_fields_and_adds_empty_contract_defaults() -> None:
    response = AnalyzeResponse(
        url="https://example.com",
        seo_score=80,
        aeo_score=75,
        issues=["Missing title"],
        recommendations=["Add a title"],
    )

    assert response.issues == ["Missing title"]
    assert response.recommendations == ["Add a title"]
    assert response.aeo_criteria == []
    assert response.seo_rule_results == []
    assert response.correction_verifications == []
    assert response.aeo_readiness_score is None


def test_seo_rule_result_rejects_unknown_rule_id() -> None:
    with pytest.raises(ValidationError):
        SEORuleResult(rule_id="seo.unknown", passed=False)
