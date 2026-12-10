# RankPilot Patent Validation Results

Validation date: 2026-12-10
Environment: `Rankpilot-integration`; published `develop` baseline `30b2d20`.

## Validation scope and provenance

- **Controlled/deterministic:** The AEO and SEO experiments call the real analyzers with controlled HTML/PageData fixtures; they do not crawl public sites or call Gemini.
- **Mocked:** The local browser-to-backend fixture run used the real Vite dashboard, FastAPI route, crawler, analyzers, and verifier, but a fixture AI client. A separate intercepted UI smoke test covers unavailable metrics, verification statuses, and escaped content. Neither is live Gemini evidence.
- **Live URL, no Gemini:** The real-world API runs below crawled Books to Scrape, MDN, and Reddit with the Gemini integration unavailable. Destination-status probes are separate crawler GETs, not status codes returned by the analysis API.
- **Live Gemini:** The final section records one authorized real Books to Scrape analysis using `gemini-3.1-flash-lite`, with deterministic correction verification. Its dashboard screenshots replay that recorded AI response; they do not make a second generation call.
- Evidence coverage measures the share of criterion weight evaluable from the retrieved static HTML. It does not establish that dynamic/browser-rendered content was fetched or that the page's full content was available.

## Patent 1: coverage-aware AEO

The criterion total is 95. Calculations use:

- readiness = `100 * passed_weight / evaluated_weight`, or null at zero evaluated weight
- coverage = `100 * evaluated_weight / 95`
- adjusted score = `100 * passed_weight / 95`, or null at zero evaluated weight

| Fixture | Pass states | Passed / evaluated weight | Legacy AEO score | Readiness | Coverage | Adjusted |
|---|---:|---:|---:|---:|---:|---:|
| All criteria pass | 7 | 95 / 95 | 75 | 100.0 | 100.0 | 100.0 |
| All criteria fail | 0 | 0 / 95 | 5 | 0.0 | 100.0 | 0.0 |
| Partial evidence: text and structure unavailable; data and freshness available | 2 | 10 / 10 | 75 | 100.0 | 10.526315789473685 | 10.526315789473685 |
| No criterion evidence available | 0 | 0 / 0 | 15 | null | 0.0 | null |

The full-pass and partial-evidence fixtures both produce 100 readiness, but coverage differs (100.0 versus 10.526315789473685). For the partial case, `100 * 10 / 10 = 100` readiness and `100 * 10 / 95 = 10.526315789473685` coverage and adjusted score. The legacy score remains independent and is not substituted for these measurements.

## Patent 2: deterministic SEO correction verification

Each action was tested on a local HTML copy. `original_html_unchanged` compares the original `PageData.raw_html` before and after verification.

| Case | Original score | Simulated score | Target resolved | Regressions | Status | Original HTML unchanged |
|---|---:|---:|---|---|---|---|
| `set_title` | 80 | 100 | true | none | verified | yes |
| `set_meta_description` | 80 | 100 | true | none | verified | yes |
| `insert_h1` | 80 | 100 | true | none | verified | yes |
| Unsafe title containing script markup | 80 | null | null | none | rejected | yes |
| Injected regression during simulated re-analysis | 80 | 80 | true | `seo.images_alt` | rejected | yes |
| Unsupported `seo.images_alt` correction | 100 | null | null | none | unverifiable | yes |
| Missing source HTML | 20 | null | null | none | unverifiable | yes |

The regression case deliberately injects an `images_alt` failure into the second analyzer result to exercise regression handling; it is not evidence that the supported text correction naturally causes this regression. Unsafe-action reason: “Corrective action failed schema validation.” Missing-source reason: “Source HTML is unavailable for deterministic re-analysis.”

## Real local browser-to-backend check

The browser submitted `http://127.0.0.1:8767/fixture` to the actual `http://localhost:8000/api/v1/analyze` endpoint. The fixture intentionally omitted only the title; its local response was delayed to make loading visible.

- HTTP response: 200; browser-observed duration: 1,323 ms; loading state displayed.
- Legacy response: SEO score 80, AEO score 75, issue `Missing title`.
- Structured SEO results: title failed; meta description, H1, image-alt, and content-length rules passed. Extracted evidence was displayed.
- AI fixture action: `set_title`; verifier returned `verified`, original score 80, simulated score 100, target resolved, no regressions.
- The API and UI retained the original SEO score of 80; the simulation was labelled independent and not applied to the live page.
- After stopping FastAPI, a second submission displayed the network error message and retained the previous result.

The 45-second frontend timeout exceeds the configured 10-second crawler request timeout plus the 30-second total AI budget by 5 seconds. The observed local request completed in 1.323 seconds. This is not a hard end-to-end ceiling for all URLs: redirects, slow streaming responses, or DNS behavior can extend crawler time beyond a simple single-request estimate.

## Real-world URL end-to-end runs

Run date: 2026-12-10. Each analysis was submitted in the local browser at `http://127.0.0.1:5173/` to the real local FastAPI endpoint at `http://localhost:8000/api/v1/analyze`; API responses were not intercepted. Browser elapsed time is measured from submit click through receipt of the API response. The API does not expose the crawler's destination HTTP status, so destination status and extraction availability below come from a separate `CrawlerService` GET using its normal configured headers and timeout. These status probes returned the same title and word count as the corresponding API analysis. Each API request itself returned HTTP 200.

| Target | Destination GET | Extraction | SEO / legacy AEO | Readiness / coverage / adjusted | Browser API elapsed | AI / correction |
|---|---:|---|---|---|---:|---|
| [Books to Scrape](https://books.toscrape.com/) | 200 | Success; title `All products | Books to Scrape - Sandbox`; 317 words; 51,334 raw HTML bytes | 80 / 25; issue: `Missing meta description` | 42.1053 / 100 / 42.1053 (40/95 passed/evaluated) | 2,906 ms | `not_configured`; no verifications |
| [MDN HTML](https://developer.mozilla.org/en-US/docs/Web/HTML) | 200 | Success; title `HTML: HyperText Markup Language | MDN`; 1,805 words; 187,567 raw HTML bytes | 100 / 50; no legacy issues | 68.4211 / 100 / 68.4211 (65/95 passed/evaluated) | `null` (API did not return an AI status); no verifications |
| [Reddit](https://www.reddit.com/) | 200 | Success; title `Reddit`; 1 word; 8,397 raw HTML bytes | 40 / 5; issues: `Missing meta description`, `Missing H1`, `Content is too short` | 0 / 100 / 0 (0/95 passed/evaluated) | 857 ms | `not_configured`; no verifications |

Crawler evidence availability: Books to Scrape reported all extracted evidence fields present; MDN reported images absent and the other fields present; Reddit reported title/text present and meta description, H1, headings, images, and document structure absent. Coverage here is only retrieved static-HTML criterion evaluability; the crawler does not execute page JavaScript.

All three frontend requests rendered `Analysis completed` without an API error. The dashboard displayed the legacy scores, all returned AEO metrics and criteria/evidence, SEO rules, and the per-response AI state. No corrective actions were available, so no deterministic correction verifications ran. The environment had no `GEMINI_API_KEY`; no live Gemini calls were made.

The criterion evidence below is from each API response. Long text or heading observations are excerpts; truncation is identified rather than presented as complete source text. For all criteria, `unavailable_reason` was `null`; these were evaluated pass/fail results, not unavailable results.

### Books to Scrape criteria

| Criterion (weight) | State | Returned evidence |
|---|---|---|
| Heading structure (20) | pass | `document_structure` excerpt: H1 `All products`, followed by extracted H3 product headings including `A Light in the ...` and `Tipping the Velvet`; remaining headings omitted here. |
| Question-like content (20) | fail | `text`: extracted text begins `All products | Books to Scrape - Sandbox Books to Scrape We love being scraped! Home All products...`; expected question-like wording or a question mark. |
| Content depth (20) | pass | `word_count`: 317; threshold 300. |
| FAQ signal (20) | fail | `text`: `No configured FAQ signal was found in extracted text.` |
| Question-answer structure (5) | fail | `document_structure`: `No question heading followed by a non-empty answer block was found.` |
| Structured data (5) | fail | `raw_html`: `No supported JSON-LD schema types were detected in source HTML.` |
| Freshness (5) | fail | `raw_html`: `No configured freshness marker was found in source HTML.` |

### MDN HTML criteria

| Criterion (weight) | State | Returned evidence |
|---|---|---|
| Heading structure (20) | pass | `document_structure`: H1 `HTML: HyperText Markup Language`; H2s include `In this article`, `Beginner's tutorials`, `Guides`, `How to`, and `Reference`. |
| Question-like content (20) | pass | `text` excerpt returned by API: `t This article provides a brief tour of what HTML is and how to use it...`; the observed text includes `how to use it`. |
| Content depth (20) | pass | `word_count`: 1,805; threshold 300. |
| FAQ signal (20) | fail | `text`: `No configured FAQ signal was found in extracted text.` |
| Question-answer structure (5) | fail | `document_structure`: `No question heading followed by a non-empty answer block was found.` |
| Structured data (5) | fail | `raw_html`: `No supported JSON-LD schema types were detected in source HTML.` |
| Freshness (5) | pass | `raw_html` contains `<time datetime="2026-09-11T01:19:47.000Z">Sep 11, 2026</time>`. |

### Reddit criteria

| Criterion (weight) | State | Returned evidence |
|---|---|---|
| Heading structure (20) | fail | `document_structure`: `No heading elements found in the extracted document.` |
| Question-like content (20) | fail | `text`: `Reddit`. |
| Content depth (20) | fail | `word_count`: 1; threshold 300. |
| FAQ signal (20) | fail | `text`: `No configured FAQ signal was found in extracted text.` |
| Question-answer structure (5) | fail | `document_structure`: `No question heading followed by a non-empty answer block was found.` |
| Structured data (5) | fail | `raw_html`: `No supported JSON-LD schema types were detected in source HTML.` |
| Freshness (5) | fail | `raw_html`: `No configured freshness marker was found in source HTML.` |

Reddit did not return an HTTP denial or crawler error in these runs: the destination returned HTTP 200 and extraction succeeded, but only the title and one word were available to the analyzer. The observed response does not confirm access denial and does not determine whether the sparse content is a JavaScript-rendered shell or a restriction/interstitial; no restriction was bypassed, and no block is claimed without evidence. The crawler does not execute page JavaScript.

These three URLs are retained as the canonical real-world inputs for later regression runs and demonstration screenshots. Results may vary as the sites change or apply rate limits. The screenshot provenance and links are recorded below.

## Final validation and limitations

Evidence coverage represents retrieved static-HTML criterion evaluability only. Reddit returned sparse extracted HTML; an access denial was not confirmed. Only `set_title`, `set_meta_description`, and `insert_h1` are supported corrective operations. Verification simulates an isolated HTML change, does not alter the target page, and does not guarantee ranking improvement. SSRF protection is incomplete; use the crawler on localhost only.

- Python suite: 117 passed.
- `pip check`: no broken requirements.
- Frontend production build and `npx tsc --noEmit -p tsconfig.json`: passed.
- `git diff --check`: passed.
- Browser rendering check confirmed HTML-like AI/page evidence remained text, with no injected image element.
- A live Gemini validation was completed below; its recorded result was replayed in the Books dashboard screenshots without a second generation call.
- The crawler still accepts arbitrary HTTP(S) URLs without private/loopback IP, DNS-rebinding, or redirect-target validation. Do not expose it to untrusted users until SSRF protections are implemented.

## Live Gemini validation addendum

Run date: 2026-12-10. Executed from `Rankpilot-integration` using the previously validated `Rankpilot-baseline-contract/.venv`. `GEMINI_API_KEY` was present in the process environment; its value was not displayed or recorded. The local backend was started on `127.0.0.1:8000` and returned healthy. One real `POST /api/v1/analyze` request analyzed [Books to Scrape](https://books.toscrape.com/) using `gemini-3.1-flash-lite`; no mocked AI, additional generation calls, or retries were used.

- API response time: 6,993 ms.
- Original SEO score: 80; original issue: `Missing meta description`. AEO score: 25.
- AI status: `generated`.
- Explanation: `A meta description provides a summary of the page content to search engines, which helps improve click-through rates from search engine results pages by informing users what the page contains.`
- Recommendation: `Add a unique and descriptive meta description that summarizes the collection of books available on this page to encourage users to click.`
- Corrective action: `seo.meta_description_present` / `set_meta_description` - `Browse our extensive collection of books across various genres. Find everything from fiction and history to science and biography at Books to Scrape.`
- Deterministic verification: `verified`; target resolved; simulated SEO score 100; regressions: none.
- The API's original score remained 80 and was not replaced by the simulated score. A deterministic check using the returned action confirmed the fetched `PageData.raw_html` remained byte-for-byte unchanged through verification.

This live run supersedes the earlier pending-live-validation note above; the prior fixture and mock-only results remain historical.

## Dashboard demonstration screenshots

The PNG captures below were taken from the actual local RankPilot dashboard at a 1440 × 1150 viewport. The Books screenshots use a fresh real deterministic Books analysis for score/evidence and replay only the previously recorded real Gemini recommendation, action, and verification into the dashboard. The replay is watermarked, includes the recorded 6,993 ms duration, and made no Gemini call. MDN and Reddit were submitted to the real local API with Gemini disabled and no response interception.

| Demonstration | Screenshot | Provenance |
|---|---|---|
| Books to Scrape dashboard | [books-to-scrape-replayed-dashboard.png](screenshots/books-to-scrape-replayed-dashboard.png) | Real crawl and deterministic scores; recorded live Gemini response replayed |
| Coverage-aware AEO mechanism | [books-to-scrape-aeo-coverage-replay.png](screenshots/books-to-scrape-aeo-coverage-replay.png) | Same recorded Books result; replay watermark visible |
| Live Gemini correction verification | [books-to-scrape-live-correction-verification-replay.png](screenshots/books-to-scrape-live-correction-verification-replay.png) | Recorded live `verified` action; replay watermark visible |
| MDN HTML dashboard | [mdn-html-dashboard.png](screenshots/mdn-html-dashboard.png) | Live URL analysis through local API; no Gemini |
| Reddit dashboard | [reddit-sparse-static-html-dashboard.png](screenshots/reddit-sparse-static-html-dashboard.png) | Live URL analysis through local API; sparse static HTML; no Gemini |

These are demonstration captures, not independent patent measurements. See the controlled fixture tables above for tested pass/fail and regression cases.

## Final validation run

- Python test suite: **117 passed**.
- `pip check`: **passed**.
- Frontend production build: **passed**.
- TypeScript check (`npx tsc --noEmit -p tsconfig.json`): **passed**.
- `git diff --check`: **passed**.
- Gemini was not called during screenshot capture or final automated testing.
