from pathlib import Path
import sys
from unittest.mock import Mock

import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from crawler.src.core.config import CrawlerConfig
from crawler.src.parsers.html_parser import (
    PageData,
    DocumentBlock,
    extract_page_data_from_html,
    extract_seo_data,
    parse_html,
)
from crawler.src.services.crawler_service import CrawlerService


def _mock_response(html: str, status_code: int = 200) -> Mock:
    response = Mock()
    response.text = html
    response.status_code = status_code
    response.raise_for_status.return_value = None
    return response


def test_crawler_config_defaults() -> None:
    config = CrawlerConfig()

    assert config.timeout_seconds == 10.0
    assert config.max_pages == 100
    assert config.respect_robots_txt is True
    assert 'RankPilotCrawler' in config.user_agent


def test_html_parser_parses_small_document() -> None:
    document = parse_html('<html><body><h1>RankPilot</h1></body></html>')

    assert document.h1 is not None
    assert document.h1.text == 'RankPilot'


def test_crawler_service_import_and_instantiation() -> None:
    service = CrawlerService()

    description = service.describe()

    assert description['timeout_seconds'] == 10.0
    assert description['max_pages'] == 100


def test_fetch_and_offline_extraction_share_parser(monkeypatch) -> None:
    html = (
        "<html><head><title>Fixture</title>"
        '<meta name="description" content="Offline fixture"></head>'
        "<body><h1>Primary <em>heading</em></h1><h2>Section</h2>"
        "<p>Example body text.</p><img src=\"image.png\" alt=\"Example\"></body></html>"
    )
    response = _mock_response(html)
    get = Mock(return_value=response)
    monkeypatch.setattr("crawler.src.services.crawler_service.requests.get", get)

    service = CrawlerService()
    online_result = service.fetch_and_extract("https://fixture.invalid")
    offline_result = extract_page_data_from_html(html, "https://fixture.invalid", status_code=200)

    get.assert_called_once()
    assert online_result == offline_result
    assert offline_result.raw_html == html
    assert offline_result.title == "Fixture"
    assert offline_result.h1_tags == ["Primary heading"]
    assert offline_result.document_structure == [
        DocumentBlock(tag="h1", text="Primary heading"),
        DocumentBlock(tag="h2", text="Section"),
        DocumentBlock(tag="p", text="Example body text."),
    ]
    assert set(offline_result.evidence_availability.values()) == {"present"}
    assert offline_result.status_code == 200


def test_offline_extraction_does_not_make_network_calls(monkeypatch) -> None:
    get = Mock(side_effect=AssertionError("offline extraction made a network call"))
    monkeypatch.setattr("crawler.src.services.crawler_service.requests.get", get)

    result = extract_page_data_from_html("<p>Local fixture</p>", "fixture://local")

    get.assert_not_called()
    assert result.text == "Local fixture"


def test_missing_elements_are_confirmed_absent() -> None:
    result = extract_page_data_from_html("<html><body><p>Body text</p></body></html>", "fixture://local")

    assert result.title == ""
    assert result.meta_description == ""
    assert result.h1_tags == []
    assert result.h1_count == 0
    assert result.evidence_availability["title"] == "absent"
    assert result.evidence_availability["meta_description"] == "absent"
    assert result.evidence_availability["h1"] == "absent"
    assert result.evidence_availability["headings"] == "absent"
    assert result.evidence_availability["text"] == "present"


def test_empty_and_malformed_html_are_deterministic() -> None:
    for html in ("", "   ", "<html><body><h1>Broken<p>Open"):
        first = extract_page_data_from_html(html, "fixture://local")
        second = extract_page_data_from_html(html, "fixture://local")

        assert first == second
        assert first.raw_html == html
        assert first.evidence_availability["h1"] == (
            "present" if first.h1_tags else "absent"
        )


def test_heading_structure_and_missing_h1_fixture() -> None:
    multiple_headings = (
        "<body><h1>First</h1><p>Intro</p><h2>Second <em>nested</em></h2>"
        "<li>Item</li></body>"
    )
    result = extract_page_data_from_html(multiple_headings, "fixture://local")

    assert result.h1_tags == ["First"]
    assert result.h1_count == len(result.h1_tags) == 1
    assert [(block.tag, block.text) for block in result.document_structure] == [
        ("h1", "First"),
        ("p", "Intro"),
        ("h2", "Second nested"),
        ("li", "Item"),
    ]

    missing_h1 = extract_page_data_from_html("<body><p>No heading</p></body>", "fixture://local")
    assert missing_h1.h1_tags == []
    assert missing_h1.h1_count == len(missing_h1.h1_tags) == 0
    assert missing_h1.evidence_availability["h1"] == "absent"


def test_fetch_failure_marks_evidence_unavailable(monkeypatch) -> None:
    get = Mock(side_effect=requests.exceptions.ConnectionError("fixture connection failure"))
    monkeypatch.setattr("crawler.src.services.crawler_service.requests.get", get)

    service = CrawlerService()
    result = service.fetch_and_extract("https://fixture.invalid")

    assert result.error != ""
    assert set(result.evidence_availability.values()) == {"unavailable"}


def test_fetch_garbage_input_returns_error(monkeypatch) -> None:
    get = Mock(side_effect=requests.exceptions.MissingSchema("fixture missing scheme"))
    monkeypatch.setattr("crawler.src.services.crawler_service.requests.get", get)

    service = CrawlerService()
    result = service.fetch_and_extract("asdasd")

    assert result.error != ""


def test_image_and_alt_counts_are_consistent(monkeypatch) -> None:
    html = '<body><img src="one.png"><img src="two.png" alt="Two"></body>'
    monkeypatch.setattr(
        "crawler.src.services.crawler_service.requests.get",
        Mock(return_value=_mock_response(html)),
    )

    service = CrawlerService()
    result = service.fetch_and_extract("https://fixture.invalid")

    assert result.error == ""
    assert result.images_missing_alt <= result.image_count


def test_raw_html_is_preserved(monkeypatch) -> None:
    html = "<html><body><h1>Original</h1></body></html>"
    monkeypatch.setattr(
        "crawler.src.services.crawler_service.requests.get",
        Mock(return_value=_mock_response(html)),
    )

    service = CrawlerService()
    result = service.fetch_and_extract("https://fixture.invalid")

    assert result.error == ""
    assert result.raw_html == html


def test_pagedata_legacy_constructor_remains_compatible() -> None:
    result = PageData("fixture://legacy", "Title", "Description", ["Heading"], 1)

    assert result.url == "fixture://legacy"
    assert result.title == "Title"
    assert result.h1_tags == ["Heading"]
    assert result.raw_html == ""
    assert result.document_structure == []
    assert set(result.evidence_availability.values()) == {"unavailable"}


def test_legacy_extract_seo_data_signature_preserves_raw_html() -> None:
    html = "<html><body><h1>Legacy</h1></body></html>"
    result = extract_seo_data(parse_html(html), "fixture://legacy", html)

    assert result.raw_html == html
    assert result.h1_tags == ["Legacy"]