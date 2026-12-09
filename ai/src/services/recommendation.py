from __future__ import annotations

import json
from dataclasses import dataclass

from google.genai.errors import APIError
from httpx import HTTPError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.schemas.seo import SEORuleResult
from app.schemas.verification import AIStatus, CorrectiveAction
from crawler.src.parsers.html_parser import PageData
from seo.src.seo_analyzer import SEOAnalyzer, SEOResult

from ..clients.base import AIClientProtocol
from ..prompts.seo_recommendation import (
    SEO_RECOMMENDATION_PROMPT,
    STRUCTURED_SEO_RECOMMENDATION_PROMPT,
)


_SUPPORTED_OPERATIONS: dict[str, str] = {
    "seo.title_present": "set_title",
    "seo.meta_description_present": "set_meta_description",
    "seo.h1_present": "insert_h1",
}


class StructuredSEORecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    explanation: str = Field(min_length=1, max_length=2000)
    recommendation: str = Field(min_length=1, max_length=2000)
    corrective_action: CorrectiveAction


@dataclass(frozen=True, slots=True)
class StructuredRecommendationResult:
    status: AIStatus
    recommendation: StructuredSEORecommendation | None = None
    reason: str | None = None


def generate_recommendation(
    issue: str,
    page_context: str,
    client: AIClientProtocol,
) -> str:
    """Generate an AI recommendation for an SEO issue."""

    if not issue.strip():
        raise ValueError("SEO issue cannot be empty.")

    if not page_context.strip():
        raise ValueError("Page context cannot be empty.")

    prompt = SEO_RECOMMENDATION_PROMPT.render(
        issue=issue,
        page_context=page_context,
    )

    return client.generate(prompt)


def generate_structured_recommendation(
    rule_result: SEORuleResult,
    page_data: PageData,
    client: AIClientProtocol | None = None,
    *,
    seo_result: SEOResult | None = None,
) -> StructuredRecommendationResult:
    """Generate one structured recommendation for an evidence-backed failed rule."""
    operation = _SUPPORTED_OPERATIONS.get(rule_result.rule_id)
    if operation is None:
        raise ValueError("The SEO rule has no supported corrective operation.")
    if rule_result.passed:
        raise ValueError("A structured recommendation requires a failed SEO rule.")
    if not rule_result.evidence:
        raise ValueError("The failed SEO rule must include extracted evidence.")

    source_result = (
        seo_result
        if seo_result is not None
        else SEOAnalyzer().analyze(page_data)
    )
    actual_rule = next(
        (
            result
            for result in source_result.rule_results
            if result.rule_id == rule_result.rule_id
        ),
        None,
    )
    if actual_rule is None or actual_rule.passed or actual_rule != rule_result:
        raise ValueError("The supplied failure and evidence do not match PageData.")

    if client is None:
        from ..clients.gemini_client import GeminiClient

        try:
            client = GeminiClient()
        except ValueError:
            return StructuredRecommendationResult(
                status="not_configured",
                reason="Gemini credentials are not configured.",
            )

    evidence_json = json.dumps(
        {
            "rule_id": rule_result.rule_id,
            "evidence": [item.model_dump() for item in rule_result.evidence],
            "page_title": page_data.title,
            "meta_description": page_data.meta_description,
            "h1_tags": page_data.h1_tags,
            "extracted_text": page_data.text[:3000],
        },
        ensure_ascii=True,
    )
    prompt = STRUCTURED_SEO_RECOMMENDATION_PROMPT.render(
        target_rule_id=rule_result.rule_id,
        operation=operation,
        evidence_json=evidence_json,
    )

    try:
        response_text = client.generate(prompt)
    except (
        APIError,
        HTTPError,
        OSError,
        RuntimeError,
        TimeoutError,
        ValueError,
    ) as error:
        return StructuredRecommendationResult(
            status="failed",
            reason=f"AI provider request failed ({type(error).__name__}).",
        )

    try:
        recommendation = StructuredSEORecommendation.model_validate_json(response_text)
    except ValidationError:
        return StructuredRecommendationResult(
            status="invalid_response",
            reason="AI response did not match the structured recommendation contract.",
        )

    action = recommendation.corrective_action
    if (
        action.target_rule_id != rule_result.rule_id
        or action.operation != operation
    ):
        return StructuredRecommendationResult(
            status="invalid_response",
            reason="AI response targeted a different rule or operation.",
        )

    return StructuredRecommendationResult(
        status="generated",
        recommendation=recommendation,
    )