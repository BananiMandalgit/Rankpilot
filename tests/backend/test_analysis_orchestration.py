import json
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from crawler.src.parsers.html_parser import PageData, extract_page_data_from_html
from seo.src.seo_analyzer import SEOAnalyzer


client = TestClient(app)


def _html(word_count: int = 320) -> str:
    body = " ".join(f"word{index}" for index in range(word_count))
    return (
        '<html><head><script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Article"}'
        "</script><meta property=\"article:modified_time\" content=\"2026-01-01\">"
        "</head><body><h2>How does RankPilot work?</h2>"
        f"<p>Frequently Asked Questions. {body}</p>"
        "<h3>Further details</h3>"
        "</body></html>"
    )


def _page(html: str | None = None) -> PageData:
    return extract_page_data_from_html(
        _html() if html is None else html,
        "https://fixture.example",
        status_code=200,
    )


def _action_response(rule_id: str, operation: str, value: str) -> str:
    return json.dumps(
        {
            "explanation": f"The page is missing {rule_id}.",
            "recommendation": f"Add the missing {rule_id}.",
            "corrective_action": {
                "target_rule_id": rule_id,
                "operation": operation,
                "value": value,
            },
        }
    )


class MockAIClient:
    def __init__(self, responses: list[str] | None = None, error: Exception | None = None):
        self.responses = list(responses or [])
        self.error = error
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        if not self.responses:
            return "Explanation:\nLegacy recommendation"
        return self.responses.pop(0)

    def generate_with_timeout(self, prompt: str, *, timeout_ms: int) -> str:
        return self.generate(prompt)


class BudgetAIClient(MockAIClient):
    def __init__(
        self,
        responses: list[str],
        delays: list[float],
    ) -> None:
        super().__init__(responses)
        self.delays = list(delays)
        self.timeouts: list[int] = []

    def generate_with_timeout(self, prompt: str, *, timeout_ms: int) -> str:
        self.timeouts.append(timeout_ms)
        delay = self.delays.pop(0)
        if delay * 1000 >= timeout_ms:
            time.sleep(timeout_ms / 1000)
            raise TimeoutError("AI analysis time budget exhausted.")
        time.sleep(delay)
        return self.generate(prompt)


def _patch_crawler(monkeypatch, page_data: PageData) -> None:
    def fetch_and_extract(self, url: str) -> PageData:
        return page_data

    monkeypatch.setattr(
        "crawler.src.services.crawler_service.CrawlerService.fetch_and_extract",
        fetch_and_extract,
    )


def _patch_ai(monkeypatch, ai_client: MockAIClient | None) -> None:
    monkeypatch.setattr(
        "app.services.analysis.AnalysisService._get_ai_client",
        lambda self: ai_client,
    )


def _three_action_client() -> MockAIClient:
    return MockAIClient(
        [
            _action_response("seo.title_present", "set_title", "RankPilot guide"),
            _action_response(
                "seo.meta_description_present",
                "set_meta_description",
                "A concise guide to RankPilot.",
            ),
            _action_response("seo.h1_present", "insert_h1", "RankPilot guide"),
        ]
    )


def test_api_integrates_both_patents_and_preserves_original_scores(monkeypatch) -> None:
    page_data = _page()
    _patch_crawler(monkeypatch, page_data)
    ai_client = _three_action_client()
    _patch_ai(monkeypatch, ai_client)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})

    assert response.status_code == 200
    data = response.json()
    assert data["seo_score"] == 40
    assert data["aeo_score"] == 75
    assert data["issues"] == ["Missing title", "Missing meta description", "Missing H1"]
    assert len(data["recommendations"]) == 3
    assert data["ai_status"] == "generated"
    assert [item["state"] for item in data["aeo_criteria"]] == ["pass"] * 7
    assert data["aeo_readiness_score"] == 100.0
    assert data["aeo_evidence_coverage"] == 100.0
    assert data["aeo_coverage_adjusted_score"] == 100.0
    assert [item["rule_id"] for item in data["seo_rule_results"]] == [
        "seo.title_present",
        "seo.meta_description_present",
        "seo.h1_present",
        "seo.images_alt",
        "seo.content_length",
    ]
    assert [item["status"] for item in data["correction_verifications"]] == [
        "verified",
        "verified",
        "verified",
    ]
    assert all(item["before_score"] == 40 for item in data["correction_verifications"])
    assert all(item["simulated_after_score"] == 60 for item in data["correction_verifications"])
    assert len(ai_client.prompts) == 3
    assert "Suggested:" in data["recommendations"][0]


def test_api_reports_missing_credentials_without_losing_deterministic_results(monkeypatch) -> None:
    _patch_crawler(monkeypatch, _page())
    _patch_ai(monkeypatch, None)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert data["seo_score"] == 40
    assert data["aeo_score"] == 75
    assert data["ai_status"] == "not_configured"
    assert data["recommendations"] == []
    assert data["correction_verifications"] == []
    assert len(data["seo_rule_results"]) == 5
    assert len(data["aeo_criteria"]) == 7


def test_api_reports_provider_failure_and_keeps_deterministic_results(monkeypatch) -> None:
    _patch_crawler(monkeypatch, _page())
    ai_client = MockAIClient(error=TimeoutError("provider timeout"))
    _patch_ai(monkeypatch, ai_client)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert data["seo_score"] == 40
    assert data["ai_status"] == "failed"
    assert data["recommendations"] == []
    assert data["correction_verifications"] == []
    assert len(ai_client.prompts) == 3
    assert "provider timeout" not in response.text


def test_api_handles_partial_ai_success(monkeypatch) -> None:
    _patch_crawler(monkeypatch, _page())
    ai_client = MockAIClient(
        [
            _action_response("seo.title_present", "set_title", "RankPilot guide"),
            "invalid response",
            "invalid response",
        ]
    )
    _patch_ai(monkeypatch, ai_client)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert data["ai_status"] == "generated"
    assert len(data["recommendations"]) == 1
    assert len(data["correction_verifications"]) == 1
    assert data["correction_verifications"][0]["status"] == "verified"


def test_api_returns_rejected_verification_when_correction_does_not_resolve_target(
    monkeypatch,
) -> None:
    _patch_crawler(monkeypatch, _page())
    ai_client = MockAIClient(
        [_action_response("seo.title_present", "set_title", "RankPilot guide")]
    )
    _patch_ai(monkeypatch, ai_client)
    monkeypatch.setattr(
        SEOAnalyzer,
        "_apply_correction",
        staticmethod(lambda html, action: html),
    )

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    verification = response.json()["correction_verifications"][0]

    assert response.status_code == 200
    assert verification["status"] == "rejected"
    assert verification["target_resolved"] is False
    assert verification["reason"]


def test_api_returns_unverifiable_when_source_html_is_missing(monkeypatch) -> None:
    page_data = _page()
    page_data.raw_html = ""
    page_data.status_code = 0
    _patch_crawler(monkeypatch, page_data)
    ai_client = MockAIClient(
        [_action_response("seo.title_present", "set_title", "RankPilot guide")]
    )
    _patch_ai(monkeypatch, ai_client)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    verification = response.json()["correction_verifications"][0]

    assert response.status_code == 200
    assert verification["status"] == "unverifiable"
    assert verification["simulated_after_score"] is None
    assert verification["reason"] == "Source HTML is unavailable for deterministic re-analysis."


def test_api_preserves_partial_aeo_coverage_and_null_zero_distinction(monkeypatch) -> None:
    page_data = _page()
    page_data.evidence_availability["text"] = "unavailable"
    page_data.evidence_availability["document_structure"] = "unavailable"
    _patch_crawler(monkeypatch, page_data)
    ai_client = _three_action_client()
    _patch_ai(monkeypatch, ai_client)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert data["aeo_readiness_score"] == 100.0
    assert data["aeo_evidence_coverage"] == 100 * 10 / 95
    assert data["aeo_coverage_adjusted_score"] == 100 * 10 / 95
    assert [item["state"] for item in data["aeo_criteria"]].count("unavailable") == 5


def test_api_uses_one_ai_call_per_issue_and_keeps_legacy_recommendations(monkeypatch) -> None:
    body = " ".join(f"word{index}" for index in range(50))
    html = (
        '<html><head><title></title>'
        '<meta name="description" content="Description"></head><body>'
        f"<h1>Heading</h1><p>{body}</p><img src=\"i.png\" alt=\"image\">"
        "</body></html>"
    )
    page_data = _page(html)
    _patch_crawler(monkeypatch, page_data)
    ai_client = MockAIClient(
        [
            _action_response("seo.title_present", "set_title", "RankPilot guide"),
            "Explanation:\nLegacy content-length recommendation",
        ]
    )
    _patch_ai(monkeypatch, ai_client)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert len(ai_client.prompts) == 2
    assert data["seo_score"] == 60
    assert len(data["correction_verifications"]) == 1
    assert len(data["recommendations"]) == 2
    assert data["recommendations"][1] == "Explanation:\nLegacy content-length recommendation"


def test_api_leaves_measurements_null_when_crawl_fails(monkeypatch) -> None:
    def fetch_and_extract(self, url: str) -> PageData:
        return PageData(url=url, error="fixture unavailable")

    monkeypatch.setattr(
        "crawler.src.services.crawler_service.CrawlerService.fetch_and_extract",
        fetch_and_extract,
    )

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert data["seo_score"] == 0
    assert data["aeo_score"] == 0
    assert data["issues"] == ["fixture unavailable"]
    assert data["aeo_readiness_score"] is None
    assert data["aeo_evidence_coverage"] is None
    assert data["aeo_coverage_adjusted_score"] is None
    assert data["aeo_criteria"] == []
    assert data["seo_rule_results"] == []


def test_api_keeps_zero_coverage_distinct_from_unproduced_metrics(monkeypatch) -> None:
    page_data = PageData(
        url="https://fixture.example",
        evidence_availability={
            "title": "unavailable",
            "meta_description": "unavailable",
            "h1": "unavailable",
            "headings": "unavailable",
            "images": "unavailable",
            "text": "unavailable",
            "document_structure": "unavailable",
        },
    )
    _patch_crawler(monkeypatch, page_data)
    _patch_ai(monkeypatch, None)

    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    data = response.json()

    assert response.status_code == 200
    assert data["aeo_readiness_score"] is None
    assert data["aeo_evidence_coverage"] == 0.0
    assert data["aeo_coverage_adjusted_score"] is None
    assert [item["state"] for item in data["aeo_criteria"]] == ["unavailable"] * 7


def test_api_stops_waiting_when_shared_ai_budget_is_exhausted(monkeypatch) -> None:
    _patch_crawler(monkeypatch, _page())
    ai_client = BudgetAIClient(
        [_action_response("seo.title_present", "set_title", "RankPilot guide")],
        [0.5],
    )
    _patch_ai(monkeypatch, ai_client)
    monkeypatch.setattr("app.services.analysis._AI_TIME_BUDGET_SECONDS", 0.12)

    started = time.monotonic()
    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    elapsed = time.monotonic() - started
    data = response.json()

    assert response.status_code == 200
    assert elapsed < 0.5
    assert len(ai_client.timeouts) == 1
    assert ai_client.timeouts[0] <= 120
    assert data["ai_status"] == "failed"
    assert data["recommendations"] == []
    assert data["seo_score"] == 40


def test_api_preserves_partial_ai_results_when_shared_budget_runs_out(monkeypatch) -> None:
    _patch_crawler(monkeypatch, _page())
    ai_client = BudgetAIClient(
        [
            _action_response("seo.title_present", "set_title", "RankPilot guide"),
            _action_response(
                "seo.meta_description_present",
                "set_meta_description",
                "A concise guide to RankPilot.",
            ),
            _action_response("seo.h1_present", "insert_h1", "RankPilot guide"),
        ],
        [0.06, 0.5],
    )
    _patch_ai(monkeypatch, ai_client)
    monkeypatch.setattr("app.services.analysis._AI_TIME_BUDGET_SECONDS", 0.2)

    started = time.monotonic()
    response = client.post("/api/v1/analyze", json={"url": "https://fixture.example"})
    elapsed = time.monotonic() - started
    data = response.json()

    assert response.status_code == 200
    assert elapsed < 0.5
    assert len(ai_client.timeouts) == 2
    assert ai_client.timeouts[1] < ai_client.timeouts[0]
    assert data["ai_status"] == "generated"
    assert len(data["recommendations"]) == 1
    assert len(data["correction_verifications"]) == 1
    assert data["correction_verifications"][0]["status"] == "verified"
    assert data["seo_score"] == 40


def test_gemini_client_uses_remaining_budget_as_request_timeout(monkeypatch) -> None:
    from ai.src.clients.gemini_client import GeminiClient

    client_options = []
    closed_clients = []

    class StubModels:
        def generate_content(self, **kwargs):
            return SimpleNamespace(text="ok")

    class StubClient:
        models = StubModels()

        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True
            closed_clients.append(self)

    def create_client(**kwargs):
        client_options.append(kwargs["http_options"])
        return StubClient()

    monkeypatch.setattr("ai.src.clients.gemini_client.genai.Client", create_client)

    gemini = GeminiClient(api_key="fixture-key")
    assert gemini.generate_with_timeout("prompt", timeout_ms=1234) == "ok"

    assert [options.timeout for options in client_options] == [30_000, 1234]
    assert len(closed_clients) == 1
