from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.schemas.verification import CorrectiveAction
from crawler.src.parsers.html_parser import PageData, extract_page_data_from_html
from seo.src.seo_analyzer import MIN_CONTENT_WORDS, SEOAnalyzer


def build_page_data(**overrides: object) -> PageData:
    base = {
        "url": "https://example.com",
        "title": "Example Title",
        "meta_description": "This is an example meta description.",
        "h1_tags": ["Example Heading"],
        "h1_count": 1,
        "images": [{"src": "/img.jpg", "alt": "Example image"}],
        "image_count": 1,
        "images_missing_alt": 0,
        "text": "word " * MIN_CONTENT_WORDS,
        "word_count": MIN_CONTENT_WORDS,
        "status_code": 200,
        "error": "",
    }
    base.update(overrides)
    return PageData(**base)


def test_all_checks_pass_score_is_100() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data())

    assert result.score == 100
    assert result.title_ok is True
    assert result.meta_description_ok is True
    assert result.h1_ok is True
    assert result.images_alt_ok is True
    assert result.content_length_ok is True
    assert result.issues == []


def test_missing_title_fails_and_scores_80() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(title=""))

    assert result.score == 80
    assert result.title_ok is False
    assert "Missing title" in result.issues


def test_missing_meta_description_fails_and_scores_80() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(meta_description=""))

    assert result.score == 80
    assert result.meta_description_ok is False
    assert "Missing meta description" in result.issues


def test_missing_h1_fails_and_scores_80() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(h1_tags=[], h1_count=0))

    assert result.score == 80
    assert result.h1_ok is False
    assert "Missing H1" in result.issues


def test_images_missing_alt_fails_and_scores_80() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(images_missing_alt=2, image_count=3))

    assert result.score == 80
    assert result.images_alt_ok is False
    assert "2 images missing ALT" in result.issues


def test_content_below_threshold_fails_and_scores_80() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(word_count=MIN_CONTENT_WORDS - 1))

    assert result.score == 80
    assert result.content_length_ok is False
    assert "Content is too short" in result.issues


def test_multiple_failures_score_is_calculated_correctly() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(
        build_page_data(
            title="",
            meta_description="",
            h1_count=0,
            h1_tags=[],
            images_missing_alt=1,
            image_count=1,
            word_count=MIN_CONTENT_WORDS - 100,
        )
    )

    assert result.score == 0
    assert len(result.issues) == 5


def test_no_images_passes_images_alt_check() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(images=[], image_count=0, images_missing_alt=0))

    assert result.images_alt_ok is True
    assert "images missing ALT" not in " ".join(result.issues)


def test_whitespace_only_title_and_meta_description_fail() -> None:
    analyzer = SEOAnalyzer()

    result = analyzer.analyze(build_page_data(title="   ", meta_description="\n\t "))

    assert result.score == 60
    assert result.title_ok is False
    assert result.meta_description_ok is False
    assert "Missing title" in result.issues
    assert "Missing meta description" in result.issues


def build_html(
    *,
    title: bool = True,
    description: bool = True,
    h1: bool = True,
) -> str:
    title_html = "<title>Original title</title>" if title else ""
    description_html = (
        '<meta name="description" content="Original description">'
        if description
        else ""
    )
    h1_html = "<h1>Original heading</h1>" if h1 else ""
    body = " ".join(f"word{index}" for index in range(MIN_CONTENT_WORDS))
    return (
        f"<html><head>{title_html}{description_html}</head><body>"
        f"{h1_html}<p>{body}</p><img src=\"image.png\" alt=\"Image\">"
        "</body></html>"
    )


def parsed_page(html: str) -> PageData:
    return extract_page_data_from_html(html, "fixture://seo", status_code=200)


@pytest.mark.parametrize(
    ("html", "action"),
    [
        (
            build_html(title=False),
            {
                "target_rule_id": "seo.title_present",
                "operation": "set_title",
                "value": 'Safe & useful "title"',
            },
        ),
        (
            build_html(description=False),
            {
                "target_rule_id": "seo.meta_description_present",
                "operation": "set_meta_description",
                "value": "Safe & useful description",
            },
        ),
        (
            build_html(h1=False),
            {
                "target_rule_id": "seo.h1_present",
                "operation": "insert_h1",
                "value": "Safe heading",
            },
        ),
    ],
)
def test_supported_corrections_verify_without_mutating_original(
    html: str,
    action: dict[str, str],
) -> None:
    page_data = parsed_page(html)
    original_html = page_data.raw_html
    before = SEOAnalyzer().analyze(page_data)

    verification = SEOAnalyzer().verify_correction(page_data, action)

    assert verification.status == "verified"
    assert verification.target_rule_id == action["target_rule_id"]
    assert verification.corrective_action == CorrectiveAction.model_validate(action)
    assert verification.before_score == 80
    assert verification.simulated_after_score == 100
    assert verification.target_resolved is True
    assert verification.regressions == []
    assert verification.evidence
    assert page_data.raw_html == original_html
    assert SEOAnalyzer().analyze(page_data).score == before.score


@pytest.mark.parametrize(
    "action",
    [
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_meta_description",
            "value": "Mismatched operation",
        },
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "<script>alert(1)</script>",
        },
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "x" * 201,
        },
        {
            "target_rule_id": "seo.meta_description_present",
            "operation": "set_meta_description",
            "value": "x" * 501,
        },
        {
            "target_rule_id": "seo.h1_present",
            "operation": "insert_h1",
            "value": "x" * 301,
        },
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "Invalid\x01control",
        },
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "   ",
        },
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "Valid text",
            "unexpected": "field",
        },
    ],
)
def test_invalid_or_unsafe_actions_are_rejected(action: dict[str, str]) -> None:
    verification = SEOAnalyzer().verify_correction(
        parsed_page(build_html(title=False)),
        action,
    )

    assert verification.status == "rejected"
    assert verification.corrective_action is None
    assert verification.reason
    assert verification.simulated_after_score is None


def test_unsupported_seo_criterion_is_unverifiable() -> None:
    verification = SEOAnalyzer().verify_correction(
        parsed_page(build_html()),
        {
            "target_rule_id": "seo.images_alt",
            "operation": "set_title",
            "value": "Not supported for this rule",
        },
    )

    assert verification.status == "unverifiable"
    assert verification.target_rule_id == "seo.images_alt"
    assert verification.reason


def test_already_passing_target_is_rejected_as_unresolved() -> None:
    verification = SEOAnalyzer().verify_correction(
        parsed_page(build_html()),
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "Replacement",
        },
    )

    assert verification.status == "rejected"
    assert verification.target_resolved is False
    assert verification.simulated_after_score is None
    assert verification.reason


def test_previously_passing_rule_regression_rejects_simulation(monkeypatch) -> None:
    analyzer = SEOAnalyzer()
    actual_analyze = analyzer.analyze
    call_count = 0

    def analyze_with_simulated_regression(page_data: PageData):
        nonlocal call_count
        call_count += 1
        result = actual_analyze(page_data)
        if call_count == 2:
            result.images_alt_ok = False
            result.score -= 20
            result.rule_results = [
                rule.model_copy(update={"passed": False})
                if rule.rule_id == "seo.images_alt"
                else rule
                for rule in result.rule_results
            ]
        return result

    monkeypatch.setattr(analyzer, "analyze", analyze_with_simulated_regression)
    verification = analyzer.verify_correction(
        parsed_page(build_html(h1=False)),
        {
            "target_rule_id": "seo.h1_present",
            "operation": "insert_h1",
            "value": "Corrected heading",
        },
    )

    assert verification.status == "rejected"
    assert verification.target_resolved is True
    assert verification.regressions == ["seo.images_alt"]
    assert verification.simulated_after_score == 80
    assert verification.reason


def test_missing_source_html_is_unverifiable() -> None:
    page_data = PageData(
        url="fixture://missing-html",
        evidence_availability={
            "title": "absent",
            "meta_description": "unavailable",
            "h1": "unavailable",
            "headings": "unavailable",
            "images": "unavailable",
            "text": "unavailable",
            "document_structure": "unavailable",
        },
    )

    verification = SEOAnalyzer().verify_correction(
        page_data,
        {
            "target_rule_id": "seo.title_present",
            "operation": "set_title",
            "value": "Added title",
        },
    )

    assert verification.status == "unverifiable"
    assert verification.reason == "Source HTML is unavailable for deterministic re-analysis."


def test_verification_is_deterministic_and_does_not_make_network_calls(monkeypatch) -> None:
    get = Mock(side_effect=AssertionError("verification attempted a network request"))
    monkeypatch.setattr("requests.get", get)
    page_data = parsed_page(build_html(title=False))
    action = {
        "target_rule_id": "seo.title_present",
        "operation": "set_title",
        "value": "Deterministic title",
    }

    first = SEOAnalyzer().verify_correction(page_data, action)
    second = SEOAnalyzer().verify_correction(page_data, action)

    get.assert_not_called()
    assert first == second


def test_structured_results_cover_all_rules_with_extracted_evidence() -> None:
    result = SEOAnalyzer().analyze(parsed_page(build_html()))

    assert [rule.rule_id for rule in result.rule_results] == [
        "seo.title_present",
        "seo.meta_description_present",
        "seo.h1_present",
        "seo.images_alt",
        "seo.content_length",
    ]
    assert all(rule.passed and rule.evidence for rule in result.rule_results)
    assert result.score == 100
    assert result.issues == []


def test_missing_element_rule_evidence_reports_confirmed_absence() -> None:
    result = SEOAnalyzer().analyze(parsed_page(build_html(title=False)))
    title_rule = result.rule_results[0]

    assert title_rule.rule_id == "seo.title_present"
    assert title_rule.passed is False
    assert title_rule.evidence[0].source == "page.title"
    assert title_rule.evidence[0].observed == "Extracted title: ''."


def test_legacy_score_and_issue_strings_remain_unchanged() -> None:
    result = SEOAnalyzer().analyze(parsed_page(build_html(title=False, h1=False)))

    assert result.score == 60
    assert result.issues == ["Missing title", "Missing H1"]
    assert [rule.passed for rule in result.rule_results] == [
        False,
        True,
        False,
        True,
        True,
    ]
