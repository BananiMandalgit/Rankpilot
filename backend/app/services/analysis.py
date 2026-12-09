from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlparse

from google.genai.errors import APIError
from httpx import HTTPError

from app.schemas.analyze import AnalyzeResponse
from app.schemas.verification import AIStatus
from app.services.aeo_analyzer import AEOAnalyzer
from crawler.src.parsers.html_parser import PageData
from crawler.src.services.crawler_service import CrawlerService
from seo.src.seo_analyzer import SEOAnalyzer, SEOResult

if TYPE_CHECKING:
    from ai.src.clients.base import AIClientProtocol
    from app.schemas.seo import SEORuleResult


class _TimeoutAwareAIClient(Protocol):
    def generate(self, prompt: str) -> str:
        ...

    def generate_with_timeout(self, prompt: str, *, timeout_ms: int) -> str:
        ...


_SUPPORTED_CORRECTIONS = {
    "seo.title_present",
    "seo.meta_description_present",
    "seo.h1_present",
}
_ISSUE_TO_RULE = {
    "Missing title": "seo.title_present",
    "Missing meta description": "seo.meta_description_present",
    "Missing H1": "seo.h1_present",
    "Content is too short": "seo.content_length",
}
_MAX_AI_CALLS_PER_ANALYSIS = 5
_AI_TIME_BUDGET_SECONDS = 30.0


@dataclass(slots=True)
class _BudgetedAIClient:
    client: _TimeoutAwareAIClient
    deadline: float
    exhausted: bool = False

    @property
    def remaining_ms(self) -> int:
        remaining = self.deadline - monotonic()
        return max(0, int(remaining * 1000))

    def generate(self, prompt: str) -> str:
        if self.exhausted:
            raise TimeoutError("AI analysis time budget exhausted.")
        timeout_ms = self.remaining_ms
        if timeout_ms <= 0:
            self.exhausted = True
            raise TimeoutError("AI analysis time budget exhausted.")
        try:
            return self.client.generate_with_timeout(prompt, timeout_ms=timeout_ms)
        except TimeoutError:
            self.exhausted = True
            raise


@dataclass(slots=True)
class AnalysisService:
    """Orchestrates one crawl, deterministic analysis, and bounded recommendations."""

    def _is_valid_url(self, url: str) -> bool:
        p = urlparse(url)
        return p.scheme in ("http", "https") and bool(p.netloc)

    def _get_ai_client(self) -> "_TimeoutAwareAIClient | None":
        from ai.src.clients.gemini_client import GeminiClient

        try:
            return GeminiClient()
        except ValueError:
            return None

    def _generate_recommendation(
        self,
        issue: str,
        page_context: str,
        client: "AIClientProtocol",
    ) -> str | None:
        from ai.src.services.recommendation import generate_recommendation

        try:
            return generate_recommendation(
                issue=issue,
                page_context=page_context,
                client=client,
            )
        except (
            APIError,
            HTTPError,
            OSError,
            RuntimeError,
            TimeoutError,
            ValueError,
        ):
            return None

    @staticmethod
    def _build_page_context(page_data: PageData) -> str:
        context = page_data.text.strip()
        if context:
            return context

        return " ".join(
            [
                page_data.title,
                page_data.meta_description,
                " ".join(page_data.h1_tags),
            ]
        ).strip()

    @staticmethod
    def _supported_failed_rules(
        seo_result: SEOResult,
    ) -> list["SEORuleResult"]:
        seen: set[str] = set()
        rules = []
        for rule in seo_result.rule_results:
            if (
                rule.rule_id in _SUPPORTED_CORRECTIONS
                and not rule.passed
                and rule.evidence
                and rule.rule_id not in seen
            ):
                rules.append(rule)
                seen.add(rule.rule_id)
        return rules

    @staticmethod
    def _legacy_only_issues(seo_result: SEOResult) -> list[str]:
        rule_ids = {rule.rule_id for rule in seo_result.rule_results}
        issues = []
        for issue in seo_result.issues:
            matching_rule = _ISSUE_TO_RULE.get(issue)
            if matching_rule in _SUPPORTED_CORRECTIONS and matching_rule in rule_ids:
                continue
            if issue not in issues:
                issues.append(issue)
        return issues

    @staticmethod
    def _render_structured_recommendation(recommendation) -> str:
        return (
            f"Explanation:\n{recommendation.explanation}\n\n"
            f"Recommendation:\n{recommendation.recommendation}\n\n"
            f"Suggested:\n{recommendation.corrective_action.value}"
        )

    @staticmethod
    def _aggregate_ai_status(
        statuses: list[AIStatus],
        generated_count: int,
    ) -> AIStatus | None:
        if generated_count:
            return "generated"
        if "invalid_response" in statuses:
            return "invalid_response"
        if "failed" in statuses:
            return "failed"
        return None

    def analyze(self, url: str) -> AnalyzeResponse:
        if not self._is_valid_url(url):
            raise ValueError("invalid url")

        try:
            page_data = CrawlerService().fetch_and_extract(url)
        except Exception as exc:
            return AnalyzeResponse(
                url=url,
                seo_score=0,
                aeo_score=0,
                issues=[f"Crawler error: {str(exc)}"],
                recommendations=[],
            )

        if page_data.error:
            return AnalyzeResponse(
                url=url,
                seo_score=0,
                aeo_score=0,
                issues=[page_data.error],
                recommendations=[],
            )

        seo_analyzer = SEOAnalyzer()
        seo_result = seo_analyzer.analyze(page_data)
        aeo_result = AEOAnalyzer().analyze(page_data)

        recommendations: list[str] = []
        correction_verifications = []
        supported_rules = self._supported_failed_rules(seo_result)
        legacy_issues = self._legacy_only_issues(seo_result)
        page_context = self._build_page_context(page_data)
        if not page_context:
            legacy_issues = []

        has_ai_work = bool(supported_rules or legacy_issues)
        ai_status: AIStatus | None = None
        if has_ai_work:
            deadline = monotonic() + _AI_TIME_BUDGET_SECONDS
            try:
                ai_client = self._get_ai_client()
            except (
                APIError,
                HTTPError,
                OSError,
                RuntimeError,
                TimeoutError,
                ValueError,
            ):
                ai_client = None
                ai_status = "failed"

            if ai_client is None and ai_status is None:
                ai_status = "not_configured"
            elif ai_client is not None:
                budgeted_client = _BudgetedAIClient(
                    client=ai_client,
                    deadline=deadline,
                )
                from ai.src.services.recommendation import (
                    generate_structured_recommendation,
                )

                statuses: list[AIStatus] = []
                generated_count = 0
                call_count = 0
                for rule in supported_rules:
                    if (
                        call_count >= _MAX_AI_CALLS_PER_ANALYSIS
                        or budgeted_client.exhausted
                        or budgeted_client.remaining_ms <= 0
                    ):
                        statuses.append("failed")
                        break
                    call_count += 1
                    outcome = generate_structured_recommendation(
                        rule,
                        page_data,
                        budgeted_client,
                        seo_result=seo_result,
                    )
                    statuses.append(outcome.status)
                    if outcome.status == "generated" and outcome.recommendation is not None:
                        generated_count += 1
                        recommendations.append(
                            self._render_structured_recommendation(
                                outcome.recommendation
                            )
                        )
                        correction_verifications.append(
                            seo_analyzer.verify_correction(
                                page_data,
                                outcome.recommendation.corrective_action,
                            )
                        )

                for issue in legacy_issues:
                    if (
                        call_count >= _MAX_AI_CALLS_PER_ANALYSIS
                        or budgeted_client.exhausted
                        or budgeted_client.remaining_ms <= 0
                    ):
                        statuses.append("failed")
                        break
                    call_count += 1
                    recommendation = self._generate_recommendation(
                        issue=issue,
                        page_context=page_context,
                        client=budgeted_client,
                    )
                    if recommendation:
                        generated_count += 1
                        recommendations.append(recommendation)
                    else:
                        statuses.append("failed")

                ai_status = self._aggregate_ai_status(statuses, generated_count)

        return AnalyzeResponse(
            url=url,
            seo_score=seo_result.score,
            aeo_score=aeo_result.aeo_score,
            issues=seo_result.issues,
            recommendations=recommendations,
            aeo_criteria=aeo_result.aeo_criteria,
            aeo_readiness_score=aeo_result.aeo_readiness_score,
            aeo_evidence_coverage=aeo_result.aeo_evidence_coverage,
            aeo_coverage_adjusted_score=aeo_result.aeo_coverage_adjusted_score,
            seo_rule_results=seo_result.rule_results,
            correction_verifications=correction_verifications,
            ai_status=ai_status,
        )
