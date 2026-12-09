# backend/app/services/aeo_analyzer.py

import json
import re

from app.schemas.aeo import (
    AEO_CRITERION_WEIGHTS,
    AEOResult,
    AEOCriterionResult,
    CriterionEvidence,
)

MIN_WORD_COUNT = 300
QUESTION_STARTERS = ("what", "why", "how", "when", "where", "who", "which")
FAQ_KEYWORDS = ("faq", "frequently asked questions", "q&a", "questions and answers")

KNOWN_SCHEMA_TYPES = {"webpage", "article", "faqpage", "howto"}
JSONLD_PATTERN = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
FRESHNESS_PATTERNS = (
    re.compile(r"datemodified", re.IGNORECASE),
    re.compile(r"article:modified_time", re.IGNORECASE),
    re.compile(r"<time[^>]+datetime", re.IGNORECASE),
)
TOTAL_AEO_WEIGHT = sum(AEO_CRITERION_WEIGHTS.values())
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


class AEOAnalyzer:
    """
    Deterministic AEO analyzer.
    Input:  PageData
    Output: AEOResult

    No LLM, no external API calls, no database, no NLP libraries.
    """

    def analyze(self, page_data) -> AEOResult:
        issues = []
        score = 100

        # ---------- original 4 checks (unchanged) ----------
        if not self._has_useful_headings(page_data.text):
            score -= 20
            issues.append("No clear heading structure detected")

        if not self._has_question_like_content(page_data.text):
            score -= 20
            issues.append("No question-like headings or content detected")

        if not self._has_enough_content(page_data.word_count):
            score -= 20
            issues.append(
                f"Content is short ({page_data.word_count} words, recommend 300+)"
            )

        if not self._has_faq_signal(page_data.text):
            score -= 20
            issues.append("No FAQ/Q&A signals detected")

        # ---------- enhancement: Question -> Answer structure ----------
        # Uses .text, which is always available. Small penalty by design
        # so it doesn't overwhelm the original 4-check scoring.
        qa_structure_ok = self._has_question_answer_structure(page_data.text)
        if not qa_structure_ok:
            score -= 5
            issues.append("No question-heading followed by an answer detected")

        # ---------- enhancements: JSON-LD + freshness (need raw HTML) ----------
        # PageData does not yet expose raw HTML. These checks safely no-op
        # (None, no penalty) until that field exists, instead of guessing.
        raw_html = getattr(page_data, "raw_html", "") or ""

        structured_data_ok = None
        schema_types_found = []
        freshness_signals_ok = None

        if raw_html:
            structured_data_ok, schema_types_found = self._detect_structured_data(raw_html)
            if not structured_data_ok:
                score -= 5
                issues.append(
                    "No structured data (JSON-LD) detected "
                    "(WebPage/Article/FAQPage/HowTo)"
                )

            freshness_signals_ok = self._has_freshness_signals(raw_html)
            if not freshness_signals_ok:
                score -= 5
                issues.append(
                    "No freshness signals detected "
                    "(dateModified / article:modified_time / <time datetime>)"
                )

        criteria = self.evaluate_criteria(page_data)
        readiness_score, evidence_coverage, coverage_adjusted_score = (
            self._calculate_coverage_scores(criteria)
        )

        return AEOResult(
            aeo_score=max(score, 0),
            issues=issues,
            aeo_criteria=criteria,
            aeo_readiness_score=readiness_score,
            aeo_evidence_coverage=evidence_coverage,
            aeo_coverage_adjusted_score=coverage_adjusted_score,
            structured_data_ok=structured_data_ok,
            schema_types_found=schema_types_found,
            qa_structure_ok=qa_structure_ok,
            freshness_signals_ok=freshness_signals_ok,
        )

    def evaluate_criteria(self, page_data) -> list[AEOCriterionResult]:
        """Evaluate the seven coverage-aware criteria from extracted page data."""
        availability = getattr(page_data, "evidence_availability", {})
        text_state = self._availability(availability, "text")
        structure_state = self._availability(availability, "document_structure")
        extracted_text = getattr(page_data, "text", "") or ""
        blocks = getattr(page_data, "document_structure", [])
        raw_html = getattr(page_data, "raw_html", "") or ""
        extraction_succeeded = any(
            state in ("present", "absent")
            for state in availability.values()
        ) if isinstance(availability, dict) else False

        results: list[AEOCriterionResult] = []

        heading_blocks = [
            block for block in blocks
            if getattr(block, "tag", "") in HEADING_TAGS
        ]
        if structure_state == "unavailable":
            results.append(self._unavailable_result(
                "aeo.heading_structure",
                "Document structure could not be inspected.",
            ))
        else:
            headings_observed = "; ".join(
                f"{block.tag}: {block.text}" for block in heading_blocks
            ) or "No heading elements found in the extracted document."
            results.append(self._evaluated_result(
                "aeo.heading_structure",
                len(heading_blocks) >= 2,
                "document_structure",
                headings_observed,
                "At least two heading elements are required.",
            ))

        question_match = self._question_evidence(extracted_text)
        if text_state == "unavailable":
            results.append(self._unavailable_result(
                "aeo.question_like_content",
                "Extracted text could not be inspected.",
            ))
        else:
            results.append(self._evaluated_result(
                "aeo.question_like_content",
                question_match is not None,
                "text",
                question_match or extracted_text or "No text was extracted from the parsed page.",
                "Question-like wording or a question mark is required.",
            ))

        if text_state == "unavailable":
            results.append(self._unavailable_result(
                "aeo.content_depth",
                "Extracted text and word count could not be inspected.",
            ))
        else:
            word_count = getattr(page_data, "word_count", 0)
            results.append(self._evaluated_result(
                "aeo.content_depth",
                word_count >= MIN_WORD_COUNT,
                "word_count",
                f"Extracted word count: {word_count}.",
                f"At least {MIN_WORD_COUNT} extracted words are required.",
            ))

        faq_match = self._faq_evidence(extracted_text)
        if text_state == "unavailable":
            results.append(self._unavailable_result(
                "aeo.faq_signal",
                "Extracted text could not be inspected for FAQ signals.",
            ))
        else:
            results.append(self._evaluated_result(
                "aeo.faq_signal",
                faq_match is not None,
                "text",
                faq_match or "No configured FAQ signal was found in extracted text.",
                "An FAQ/Q&A signal is required.",
            ))

        qa_pair = self._question_answer_evidence(blocks)
        if structure_state == "unavailable":
            results.append(self._unavailable_result(
                "aeo.question_answer_structure",
                "Ordered document structure could not be inspected.",
            ))
        else:
            qa_observed = (
                f"Question block: {qa_pair[0]}; answer block: {qa_pair[1]}"
                if qa_pair
                else "No question heading followed by a non-empty answer block was found."
            )
            results.append(self._evaluated_result(
                "aeo.question_answer_structure",
                qa_pair is not None,
                "document_structure",
                qa_observed,
                "A question heading followed by an answer block is required.",
            ))

        html_available = bool(raw_html) or extraction_succeeded
        if not html_available:
            results.append(self._unavailable_result(
                "aeo.structured_data",
                "Source HTML was unavailable for structured-data inspection.",
            ))
            results.append(self._unavailable_result(
                "aeo.freshness",
                "Source HTML was unavailable for freshness-signal inspection.",
            ))
        else:
            structured_data_ok, schema_types = self._detect_structured_data(raw_html)
            structured_observed = (
                "Supported schema types found: " + ", ".join(schema_types) + "."
                if schema_types
                else "No supported JSON-LD schema types were detected in source HTML."
            )
            results.append(self._evaluated_result(
                "aeo.structured_data",
                structured_data_ok,
                "raw_html",
                structured_observed,
                "Supported JSON-LD schema is required.",
            ))

            freshness_match = self._freshness_evidence(raw_html)
            results.append(self._evaluated_result(
                "aeo.freshness",
                freshness_match is not None,
                "raw_html",
                freshness_match or "No configured freshness marker was found in source HTML.",
                "A dateModified, article:modified_time, or time datetime marker is required.",
            ))

        return results

    @staticmethod
    def _availability(availability, field: str) -> str:
        if not isinstance(availability, dict):
            return "unavailable"
        state = availability.get(field)
        return state if state in ("present", "absent") else "unavailable"

    @staticmethod
    def _unavailable_result(criterion_id: str, reason: str) -> AEOCriterionResult:
        return AEOCriterionResult(
            criterion_id=criterion_id,
            weight=AEO_CRITERION_WEIGHTS[criterion_id],
            state="unavailable",
            unavailable_reason=reason,
        )

    @staticmethod
    def _evaluated_result(
        criterion_id: str,
        passed: bool,
        source: str,
        observed: str,
        expected: str,
    ) -> AEOCriterionResult:
        return AEOCriterionResult(
            criterion_id=criterion_id,
            weight=AEO_CRITERION_WEIGHTS[criterion_id],
            state="pass" if passed else "fail",
            evidence=[
                CriterionEvidence(
                    source=source,
                    observed=observed,
                    expected=expected,
                )
            ],
        )

    @staticmethod
    def _calculate_coverage_scores(
        criteria: list[AEOCriterionResult],
    ) -> tuple[float | None, float, float | None]:
        evaluated_weight = sum(
            criterion.weight for criterion in criteria
            if criterion.state != "unavailable"
        )
        passed_weight = sum(
            criterion.weight for criterion in criteria
            if criterion.state == "pass"
        )
        evidence_coverage = 100.0 * evaluated_weight / TOTAL_AEO_WEIGHT
        if evaluated_weight == 0:
            return None, 0.0, None
        return (
            100.0 * passed_weight / evaluated_weight,
            evidence_coverage,
            100.0 * passed_weight / TOTAL_AEO_WEIGHT,
        )

    @staticmethod
    def _question_evidence(text: str) -> str | None:
        lowered = text.lower()
        if "?" in text:
            index = text.index("?")
            start = text.rfind(" ", 0, index)
            return text[max(0, start - 100):index + 1].strip()
        for starter in QUESTION_STARTERS:
            match = re.search(rf"\b{starter}\b", lowered)
            if match:
                return text[max(0, match.start() - 40):match.end() + 80].strip()
        return None

    @staticmethod
    def _faq_evidence(text: str) -> str | None:
        lowered = text.lower()
        for keyword in FAQ_KEYWORDS:
            index = lowered.find(keyword)
            if index >= 0:
                return text[index:index + len(keyword)]
        return None

    @staticmethod
    def _question_answer_evidence(blocks) -> tuple[str, str] | None:
        for index, block in enumerate(blocks):
            question = getattr(block, "text", "").strip()
            if getattr(block, "tag", "") not in HEADING_TAGS or not question.endswith("?"):
                continue
            for answer_block in blocks[index + 1:index + 3]:
                answer = getattr(answer_block, "text", "").strip()
                if answer:
                    return question, answer
        return None

    @staticmethod
    def _freshness_evidence(raw_html: str) -> str | None:
        for pattern in FRESHNESS_PATTERNS:
            match = pattern.search(raw_html)
            if match:
                return raw_html[max(0, match.start() - 40):match.end() + 100]
        return None

    # ---------- individual checks (original 4, unchanged) ----------

    def _has_useful_headings(self, text: str) -> bool:
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        heading_like = [
            l for l in lines if len(l.split()) <= 8 and l[0:1].isupper()
        ]
        return len(heading_like) >= 2

    def _has_question_like_content(self, text: str) -> bool:
        lowered = text.lower()
        has_question_mark = "?" in text
        has_question_word = any(
            lowered.strip().startswith(q) or f" {q} " in lowered
            for q in QUESTION_STARTERS
        )
        return has_question_mark or has_question_word

    def _has_enough_content(self, word_count: int) -> bool:
        return word_count >= MIN_WORD_COUNT

    def _has_faq_signal(self, text: str) -> bool:
        lowered = text.lower()
        return any(keyword in lowered for keyword in FAQ_KEYWORDS)

    # ---------- new: Question -> Answer structure ----------

    def _has_question_answer_structure(self, text: str) -> bool:
        """
        Looks for a short question-style line, followed within 2 lines
        by a non-empty line acting as the answer.
        """
        lines = [l.strip() for l in text.split("\n")]
        for i, line in enumerate(lines):
            if line.endswith("?") and 1 <= len(line.split()) <= 12:
                for j in range(i + 1, min(i + 3, len(lines))):
                    if lines[j].strip():
                        return True
        return False

    # ---------- new: JSON-LD / structured data ----------

    def _detect_structured_data(self, raw_html: str):
        """
        Returns (found: bool, matched_types: list[str]).
        Looks for <script type="application/ld+json"> blocks and
        checks their @type (or @graph[].@type) against known types.
        """
        matches = JSONLD_PATTERN.findall(raw_html)
        if not matches:
            return False, []

        found_types = set()
        for block in matches:
            try:
                data = json.loads(block.strip())
            except (json.JSONDecodeError, ValueError):
                continue

            candidates = data if isinstance(data, list) else [data]
            for item in candidates:
                if not isinstance(item, dict):
                    continue
                self._collect_type(item.get("@type"), found_types)
                graph = item.get("@graph")
                if isinstance(graph, list):
                    for g in graph:
                        if isinstance(g, dict):
                            self._collect_type(g.get("@type"), found_types)

        matched_known = found_types & KNOWN_SCHEMA_TYPES
        return (len(matched_known) > 0), sorted(matched_known)

    def _collect_type(self, type_value, found_types: set):
        if isinstance(type_value, list):
            found_types.update(str(t).lower() for t in type_value)
        elif type_value:
            found_types.add(str(type_value).lower())

    # ---------- new: freshness signals ----------

    def _has_freshness_signals(self, raw_html: str) -> bool:
        return any(pattern.search(raw_html) for pattern in FRESHNESS_PATTERNS)