# tests/test_aeo_analyzer.py

import sys
import os

import pytest

# Allow importing from backend/app when running pytest from repo root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.services.aeo_analyzer import AEOAnalyzer
from crawler.src.parsers.html_parser import extract_page_data_from_html


class FakePageData:
    """Local stand-in for Member 1's PageData until it's published."""
    def __init__(self, text, word_count):
        self.text = text
        self.word_count = word_count


sample_good = FakePageData(
    text=(
        "What is RankPilot?\n"
        "RankPilot is an SEO and AEO analysis tool.\n\n"
        "Frequently Asked Questions\n"
        "How does it work? It crawls a page and scores it.\n"
    ) * 20,
    word_count=350,
)

sample_poor = FakePageData(
    text="Short page with no structure.",
    word_count=6,
)


def test_good_page_scores_high():
    result = AEOAnalyzer().analyze(sample_good)
    assert result.aeo_score >= 60
    assert isinstance(result.issues, list)


def test_poor_page_scores_low():
    result = AEOAnalyzer().analyze(sample_poor)
    assert result.aeo_score <= 40
    assert len(result.issues) >= 2


def test_result_shape_is_stable():
    result = AEOAnalyzer().analyze(sample_poor)
    assert hasattr(result, "aeo_score")
    assert hasattr(result, "issues")
    assert isinstance(result.aeo_score, int)


def test_score_never_negative():
    worst_case = FakePageData(text="x", word_count=0)
    result = AEOAnalyzer().analyze(worst_case)
    assert result.aeo_score >= 0
    # ---------- new tests: enhancement checks ----------

class HtmlPageData(FakePageData):
    """Extends the fixture with a raw_html attribute for the new checks."""
    def __init__(self, text, word_count, raw_html):
        super().__init__(text, word_count)
        self.raw_html = raw_html


sample_with_structured_data = HtmlPageData(
    text=(
        "What is RankPilot?\n"
        "RankPilot is an SEO and AEO analysis tool.\n"
    ) * 30,
    word_count=350,
    raw_html="""
    <html><head>
    <script type="application/ld+json">
    {"@context": "https://schema.org", "@type": "FAQPage"}
    </script>
    <meta property="article:modified_time" content="2026-01-01T00:00:00Z">
    </head><body>
    <time datetime="2026-01-01">Jan 1, 2026</time>
    </body></html>
    """,
)

sample_html_no_signals = HtmlPageData(
    text="Short page with no structure.",
    word_count=6,
    raw_html="<html><body><p>No schema or dates here.</p></body></html>",
)


def test_structured_data_detected_when_present():
    result = AEOAnalyzer().analyze(sample_with_structured_data)
    assert result.structured_data_ok is True
    assert "faqpage" in result.schema_types_found


def test_freshness_signal_detected_when_present():
    result = AEOAnalyzer().analyze(sample_with_structured_data)
    assert result.freshness_signals_ok is True


def test_structured_data_false_when_html_has_no_jsonld():
    result = AEOAnalyzer().analyze(sample_html_no_signals)
    assert result.structured_data_ok is False
    assert result.schema_types_found == []


def test_enhancement_fields_none_when_no_raw_html():
    # sample_good/sample_poor have no raw_html attribute at all
    result = AEOAnalyzer().analyze(sample_good)
    assert result.structured_data_ok is None
    assert result.freshness_signals_ok is None


def test_qa_structure_detected_on_good_page():
    result = AEOAnalyzer().analyze(sample_good)
    assert result.qa_structure_ok is True


def test_qa_structure_false_on_poor_page():
    result = AEOAnalyzer().analyze(sample_poor)
    assert result.qa_structure_ok is False


def _page_from_html(html):
    return extract_page_data_from_html(html, "fixture://aeo")


def _passing_html():
    body = " ".join(f"content{index}" for index in range(305))
    return (
        '<html><head><title>RankPilot guidance</title>'
        '<meta property="article:modified_time" content="2026-01-01">'
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Article"}'
        "</script></head><body>"
        "<h1>RankPilot overview</h1>"
        "<h2>How does RankPilot work?</h2>"
        f"<p>RankPilot analyzes webpages. {body}</p>"
        "<h2>Frequently Asked Questions</h2>"
        "</body></html>"
    )


def test_coverage_criteria_all_pass_with_exact_weights_and_scores():
    result = AEOAnalyzer().analyze(_page_from_html(_passing_html()))

    assert [criterion.state for criterion in result.aeo_criteria] == ["pass"] * 7
    assert [criterion.weight for criterion in result.aeo_criteria] == [20, 20, 20, 20, 5, 5, 5]
    assert result.aeo_readiness_score == 100.0
    assert result.aeo_evidence_coverage == 100.0
    assert result.aeo_coverage_adjusted_score == 100.0
    assert all(criterion.evidence for criterion in result.aeo_criteria)
    assert all(criterion.unavailable_reason is None for criterion in result.aeo_criteria)


def test_coverage_criteria_all_fail_on_successfully_extracted_page():
    result = AEOAnalyzer().analyze(
        _page_from_html("<html><body><p>Brief ordinary text.</p></body></html>")
    )

    assert [criterion.state for criterion in result.aeo_criteria] == ["fail"] * 7
    assert result.aeo_readiness_score == 0.0
    assert result.aeo_evidence_coverage == 100.0
    assert result.aeo_coverage_adjusted_score == 0.0
    assert all(criterion.evidence for criterion in result.aeo_criteria)


def test_mixed_criteria_use_weighted_scores():
    body = " ".join(f"detail{index}" for index in range(305))
    html = (
        "<html><body><h1>Overview</h1><h2>What is this?</h2>"
        f"<p>Here is an answer. {body}</p>"
        '<script type="application/ld+json">{"@type":"Article"}</script>'
        "</body></html>"
    )
    result = AEOAnalyzer().analyze(_page_from_html(html))
    states = {criterion.criterion_id: criterion.state for criterion in result.aeo_criteria}

    assert states == {
        "aeo.heading_structure": "pass",
        "aeo.question_like_content": "pass",
        "aeo.content_depth": "pass",
        "aeo.faq_signal": "fail",
        "aeo.question_answer_structure": "pass",
        "aeo.structured_data": "pass",
        "aeo.freshness": "fail",
    }
    assert result.aeo_readiness_score == pytest.approx(100 * 70 / 95)
    assert result.aeo_evidence_coverage == 100.0
    assert result.aeo_coverage_adjusted_score == pytest.approx(100 * 70 / 95)


def test_unavailable_text_and_structure_reduce_evidence_coverage():
    page_data = _page_from_html(_passing_html())
    page_data.evidence_availability["text"] = "unavailable"
    page_data.evidence_availability["document_structure"] = "unavailable"

    result = AEOAnalyzer().analyze(page_data)
    states = {criterion.criterion_id: criterion.state for criterion in result.aeo_criteria}

    assert states["aeo.heading_structure"] == "unavailable"
    assert states["aeo.question_like_content"] == "unavailable"
    assert states["aeo.content_depth"] == "unavailable"
    assert states["aeo.faq_signal"] == "unavailable"
    assert states["aeo.question_answer_structure"] == "unavailable"
    assert states["aeo.structured_data"] == "pass"
    assert states["aeo.freshness"] == "pass"
    assert result.aeo_readiness_score == 100.0
    assert result.aeo_evidence_coverage == pytest.approx(100 * 10 / 95)
    assert result.aeo_coverage_adjusted_score == pytest.approx(100 * 10 / 95)
    assert all(
        criterion.unavailable_reason and not criterion.evidence
        for criterion in result.aeo_criteria
        if criterion.state == "unavailable"
    )


def test_html_dependent_criteria_are_unavailable_when_raw_html_is_missing():
    page_data = _page_from_html(_passing_html())
    page_data.raw_html = ""

    result = AEOAnalyzer().analyze(page_data)
    criteria = {criterion.criterion_id: criterion for criterion in result.aeo_criteria}

    for criterion_id in ("aeo.structured_data", "aeo.freshness"):
        assert criteria[criterion_id].state == "unavailable"
        assert criteria[criterion_id].unavailable_reason
        assert criteria[criterion_id].evidence == []

    assert result.aeo_readiness_score == 100.0
    assert result.aeo_evidence_coverage == pytest.approx(100 * 85 / 95)
    assert result.aeo_coverage_adjusted_score == pytest.approx(100 * 85 / 95)


def test_html_dependent_criteria_are_unavailable_for_empty_successful_response():
    page_data = extract_page_data_from_html(
        "",
        "fixture://aeo",
        status_code=200,
    )

    result = AEOAnalyzer().analyze(page_data)
    criteria = {criterion.criterion_id: criterion for criterion in result.aeo_criteria}

    assert page_data.status_code == 200
    assert page_data.raw_html == ""
    for criterion_id in ("aeo.structured_data", "aeo.freshness"):
        assert criteria[criterion_id].state == "unavailable"
        assert criteria[criterion_id].unavailable_reason
        assert criteria[criterion_id].evidence == []

    assert result.aeo_readiness_score == 0.0
    assert result.aeo_evidence_coverage == pytest.approx(100 * 85 / 95)
    assert result.aeo_coverage_adjusted_score == 0.0


def test_html_dependent_criteria_fail_when_available_html_lacks_signals():
    html = (
        _passing_html()
        .replace('<meta property="article:modified_time" content="2026-01-01">', "")
        .replace(
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Article"}'
            "</script>",
            "",
        )
    )

    result = AEOAnalyzer().analyze(_page_from_html(html))
    states = {criterion.criterion_id: criterion.state for criterion in result.aeo_criteria}

    assert states["aeo.structured_data"] == "fail"
    assert states["aeo.freshness"] == "fail"
    assert result.aeo_evidence_coverage == 100.0


def test_zero_evaluated_criteria_returns_null_scores_and_zero_coverage():
    unavailable = {
        field: "unavailable"
        for field in (
            "title",
            "meta_description",
            "h1",
            "headings",
            "images",
            "text",
            "document_structure",
        )
    }
    page = FakePageData(text="", word_count=0)
    page.evidence_availability = unavailable
    page.document_structure = []
    page.raw_html = ""

    result = AEOAnalyzer().analyze(page)

    assert [criterion.state for criterion in result.aeo_criteria] == ["unavailable"] * 7
    assert result.aeo_readiness_score is None
    assert result.aeo_evidence_coverage == 0.0
    assert result.aeo_coverage_adjusted_score is None


def test_criteria_are_deterministic_and_legacy_score_and_issues_are_unchanged():
    analyzer = AEOAnalyzer()
    page_data = _page_from_html(_passing_html())

    first = analyzer.analyze(page_data)
    second = analyzer.analyze(page_data)
    legacy = analyzer.analyze(sample_poor)

    assert first.aeo_criteria == second.aeo_criteria
    assert first.aeo_score == second.aeo_score
    assert first.issues == second.issues
    assert legacy.aeo_score == 15
    assert legacy.issues == [
        "No clear heading structure detected",
        "No question-like headings or content detected",
        "Content is short (6 words, recommend 300+)",
        "No FAQ/Q&A signals detected",
        "No question-heading followed by an answer detected",
    ]