from dataclasses import dataclass, field
from typing import Mapping

from pydantic import ValidationError

from app.schemas.aeo import CriterionEvidence
from app.schemas.seo import SEORuleResult
from app.schemas.verification import (
    CorrectiveAction,
    CorrectionVerification,
)
from crawler.src.parsers.html_parser import PageData
from crawler.src.parsers.html_parser import extract_page_data_from_html, parse_html

MIN_CONTENT_WORDS = 300
CHECK_SCORE = 20

RULE_IDS = (
    "seo.title_present",
    "seo.meta_description_present",
    "seo.h1_present",
    "seo.images_alt",
    "seo.content_length",
)
CORRECTIVE_RULE_IDS = {
    "seo.title_present",
    "seo.meta_description_present",
    "seo.h1_present",
}
RULE_SOURCE_FIELDS = {
    "seo.title_present": "title",
    "seo.meta_description_present": "meta_description",
    "seo.h1_present": "h1",
    "seo.images_alt": "images",
    "seo.content_length": "text",
}
CORRECTION_TAGS = {
    "set_title": "title",
    "set_meta_description": "meta_description",
    "insert_h1": "h1",
}


@dataclass(slots=True)
class SEOResult:
    score: int
    title_ok: bool
    meta_description_ok: bool
    h1_ok: bool
    images_alt_ok: bool
    content_length_ok: bool
    issues: list[str] = field(default_factory=list)
    rule_results: list[SEORuleResult] = field(default_factory=list)


class SEOAnalyzer:
    """Run deterministic SEO checks against a PageData object."""

    def analyze(self, page_data: PageData) -> SEOResult:
        issues: list[str] = []

        title_ok = self._title_exists(page_data, issues)
        meta_description_ok = self._meta_description_exists(page_data, issues)
        h1_ok = self._h1_exists(page_data, issues)
        images_alt_ok = self._images_have_alt(page_data, issues)
        content_length_ok = self._content_length_ok(page_data, issues)

        passed_checks = sum(
            [title_ok, meta_description_ok, h1_ok, images_alt_ok, content_length_ok]
        )

        result = SEOResult(
            score=passed_checks * CHECK_SCORE,
            title_ok=title_ok,
            meta_description_ok=meta_description_ok,
            h1_ok=h1_ok,
            images_alt_ok=images_alt_ok,
            content_length_ok=content_length_ok,
            issues=issues,
        )
        result.rule_results = self._structured_rule_results(page_data, result)
        return result

    def verify_correction(
        self,
        page_data: PageData,
        action: CorrectiveAction | Mapping[str, object],
    ) -> CorrectionVerification:
        """Verify a validated plain-text correction against an isolated HTML copy."""
        before = self.analyze(page_data)
        action_data = action.model_dump() if isinstance(action, CorrectiveAction) else action
        target_rule_id = action_data.get("target_rule_id")

        if target_rule_id not in RULE_IDS:
            raise ValueError("target_rule_id must identify one of the five SEO rules.")

        target_id = str(target_rule_id)
        if target_id not in CORRECTIVE_RULE_IDS:
            return CorrectionVerification(
                target_rule_id=target_id,
                status="unverifiable",
                before_score=before.score,
                reason="This SEO criterion has no supported corrective operation.",
            )

        try:
            corrective_action = CorrectiveAction.model_validate(action_data)
        except ValidationError:
            return CorrectionVerification(
                target_rule_id=target_id,
                status="rejected",
                before_score=before.score,
                reason="Corrective action failed schema validation.",
            )

        before_rule = self._find_rule(before, target_id)
        if not self._source_available(page_data, target_id):
            return CorrectionVerification(
                target_rule_id=target_id,
                status="unverifiable",
                corrective_action=corrective_action,
                before_score=before.score,
                target_resolved=None,
                evidence=before_rule.evidence,
                reason="The source data for the target rule is unavailable.",
            )

        if before_rule.passed:
            return CorrectionVerification(
                target_rule_id=target_id,
                status="rejected",
                corrective_action=corrective_action,
                before_score=before.score,
                target_resolved=False,
                evidence=before_rule.evidence,
                reason="The target rule did not originally fail.",
            )

        if not self._html_source_available(page_data):
            return CorrectionVerification(
                target_rule_id=target_id,
                status="unverifiable",
                corrective_action=corrective_action,
                before_score=before.score,
                target_resolved=None,
                evidence=before_rule.evidence,
                reason="Source HTML is unavailable for deterministic re-analysis.",
            )

        original_html = page_data.raw_html
        isolated_html = self._apply_correction(original_html, corrective_action)
        simulated_page = extract_page_data_from_html(
            isolated_html,
            page_data.url,
            status_code=page_data.status_code,
        )
        after = self.analyze(simulated_page)
        after_rule = self._find_rule(after, target_id)
        target_resolved = after_rule.passed
        regressions = [
            rule.rule_id
            for rule in before.rule_results
            if rule.passed
            and rule.evidence
            and not self._find_rule(after, rule.rule_id).passed
        ]
        evidence = self._verification_evidence(before_rule, after_rule)

        if target_resolved and not regressions:
            return CorrectionVerification(
                target_rule_id=target_id,
                status="verified",
                corrective_action=corrective_action,
                before_score=before.score,
                simulated_after_score=after.score,
                target_resolved=True,
                evidence=evidence,
            )

        reason = (
            "The simulated correction caused previously passing rules to fail."
            if regressions
            else "The simulated correction did not resolve the target rule."
        )
        return CorrectionVerification(
            target_rule_id=target_id,
            status="rejected",
            corrective_action=corrective_action,
            before_score=before.score,
            simulated_after_score=after.score,
            target_resolved=target_resolved,
            regressions=regressions,
            evidence=evidence,
            reason=reason,
        )

    @staticmethod
    def _structured_rule_results(
        page_data: PageData,
        result: SEOResult,
    ) -> list[SEORuleResult]:
        passed_by_id = {
            "seo.title_present": result.title_ok,
            "seo.meta_description_present": result.meta_description_ok,
            "seo.h1_present": result.h1_ok,
            "seo.images_alt": result.images_alt_ok,
            "seo.content_length": result.content_length_ok,
        }
        availability = page_data.evidence_availability
        evidence_by_id = {
            "seo.title_present": (
                "page.title",
                f"Extracted title: {page_data.title!r}.",
                "A non-empty title is required.",
            ),
            "seo.meta_description_present": (
                "page.meta_description",
                f"Extracted meta description: {page_data.meta_description!r}.",
                "A non-empty meta description is required.",
            ),
            "seo.h1_present": (
                "page.h1",
                f"Extracted H1 count: {page_data.h1_count}; text: {page_data.h1_tags!r}.",
                "At least one H1 element is required.",
            ),
            "seo.images_alt": (
                "page.images",
                f"Extracted image count: {page_data.image_count}; images missing alt: "
                f"{page_data.images_missing_alt}; image data: {page_data.images!r}.",
                "Every extracted image must have non-empty alt text.",
            ),
            "seo.content_length": (
                "page.text",
                f"Extracted word count: {page_data.word_count}.",
                f"At least {MIN_CONTENT_WORDS} extracted words are required.",
            ),
        }

        rule_results: list[SEORuleResult] = []
        for rule_id in RULE_IDS:
            source, observed, expected = evidence_by_id[rule_id]
            state = availability.get(RULE_SOURCE_FIELDS[rule_id])
            evidence = (
                [
                    CriterionEvidence(
                        source=source,
                        observed=observed,
                        expected=expected,
                    )
                ]
                if state in ("present", "absent")
                else []
            )
            rule_results.append(
                SEORuleResult(
                    rule_id=rule_id,
                    passed=passed_by_id[rule_id],
                    evidence=evidence,
                )
            )
        return rule_results

    @staticmethod
    def _source_available(page_data: PageData, rule_id: str) -> bool:
        source_field = RULE_SOURCE_FIELDS[rule_id]
        return page_data.evidence_availability.get(source_field) in ("present", "absent")

    @staticmethod
    def _html_source_available(page_data: PageData) -> bool:
        if page_data.raw_html:
            return True
        return page_data.status_code > 0 and not page_data.error

    @staticmethod
    def _find_rule(result: SEOResult, rule_id: str) -> SEORuleResult:
        return next(rule for rule in result.rule_results if rule.rule_id == rule_id)

    @staticmethod
    def _verification_evidence(
        before: SEORuleResult,
        after: SEORuleResult,
    ) -> list[CriterionEvidence]:
        return [
            CriterionEvidence(
                source=f"before.{item.source}",
                observed=item.observed,
                expected=item.expected,
            )
            for item in before.evidence
        ] + [
            CriterionEvidence(
                source=f"after.{item.source}",
                observed=item.observed,
                expected=item.expected,
            )
            for item in after.evidence
        ]

    @staticmethod
    def _apply_correction(html: str, action: CorrectiveAction) -> str:
        soup = parse_html(html)
        tag_name = CORRECTION_TAGS[action.operation]

        if action.operation == "set_title":
            parent = soup.head
            if parent is None:
                parent = soup.new_tag("head")
                if soup.html is None:
                    html_tag = soup.new_tag("html")
                    soup.append(html_tag)
                    html_tag.insert(0, parent)
                else:
                    soup.html.insert(0, parent)
            target = parent.find("title")
            if target is None:
                target = soup.new_tag(tag_name)
                parent.append(target)
            target.clear()
            target.append(soup.new_string(action.value))
        elif action.operation == "set_meta_description":
            parent = soup.head
            if parent is None:
                parent = soup.new_tag("head")
                if soup.html is None:
                    html_tag = soup.new_tag("html")
                    soup.append(html_tag)
                    html_tag.insert(0, parent)
                else:
                    soup.html.insert(0, parent)
            target = parent.find("meta", attrs={"name": "description"})
            if target is None:
                target = soup.new_tag("meta")
                target["name"] = "description"
                parent.append(target)
            target["content"] = action.value
        else:
            target = soup.new_tag(tag_name)
            target.append(soup.new_string(action.value))
            parent = soup.body
            if parent is None:
                parent = soup.new_tag("body")
                if soup.html is None:
                    html_tag = soup.new_tag("html")
                    soup.append(html_tag)
                    html_tag.append(parent)
                else:
                    soup.html.append(parent)
            parent.insert(0, target)

        return str(soup)

    def _title_exists(self, page_data: PageData, issues: list[str]) -> bool:
        if page_data.title.strip():
            return True
        issues.append("Missing title")
        return False

    def _meta_description_exists(self, page_data: PageData, issues: list[str]) -> bool:
        if page_data.meta_description.strip():
            return True
        issues.append("Missing meta description")
        return False

    def _h1_exists(self, page_data: PageData, issues: list[str]) -> bool:
        if page_data.h1_count > 0:
            return True
        issues.append("Missing H1")
        return False

    def _images_have_alt(self, page_data: PageData, issues: list[str]) -> bool:
        if page_data.image_count == 0:
            return True
        if page_data.images_missing_alt == 0:
            return True
        issues.append(f"{page_data.images_missing_alt} images missing ALT")
        return False

    def _content_length_ok(self, page_data: PageData, issues: list[str]) -> bool:
        if page_data.word_count >= MIN_CONTENT_WORDS:
            return True
        issues.append("Content is too short")
        return False
