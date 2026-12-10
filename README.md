# RankPilot

RankPilot is a localhost-only, single-page SEO and answer-engine optimization (AEO) prototype. It fetches static HTTP(S) HTML, calculates deterministic SEO/AEO results, and optionally asks Gemini for a structured SEO correction. Its two experimental mechanisms are coverage-aware AEO scoring and deterministic verification of a proposed SEO correction against an isolated HTML copy.

> **Security:** URL-fetch SSRF protections are incomplete. Run this prototype only on a trusted local machine, keep the API bound to `127.0.0.1`, and do not expose it to a network or untrusted users.

## Requirements and installation (Windows PowerShell)

Use Python 3.12 and Node.js/npm. From a clone of this repository:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Set-Location frontend
npm ci
Set-Location ..
```

PostgreSQL and Redis are scaffolded but are not required for the single-page analysis endpoint. No database migration or Docker service is needed for the demo.

## Secure Gemini configuration

Gemini is optional; without credentials, deterministic analysis still runs. For a local live-AI session, enter the key through a secure prompt and keep it only in the backend process environment. Run this in the repository root:

```powershell
$secureKey = Read-Host "Gemini API key" -AsSecureString
$keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $env:GEMINI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
}
finally {
    Remove-Item Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    $secureKey.Dispose()
}
```

Do not put a real key in source, `.env` files, command-line arguments, logs, screenshots, or commits. The key must be provided again when a new backend process is started. The configured integration uses `gemini-3.1-flash-lite`.

## Start the application

Start the backend from the repository root in one PowerShell terminal (omit the secure-key block above when running without Gemini):

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
Set-Location frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/`. The backend health endpoint is `http://127.0.0.1:8000/api/v1/health`; analysis requests use `POST http://127.0.0.1:8000/api/v1/analyze` with `{"url":"https://example.com/"}`. Keep both services local.

## Six-module architecture and data flow

1. **Crawler** (`crawler/src/`) fetches one URL and extracts `PageData`, including source HTML and evidence-availability states.
2. **SEO analyzer** (`seo/src/`) evaluates five deterministic rules and scores 20 points per passing rule.
3. **AEO analyzer** (`backend/app/services/aeo_analyzer.py`) evaluates seven weighted criteria from extracted static content.
4. **AI recommendation** (`ai/src/`) asks Gemini for an explanation, recommendation, and schema-constrained plain-text corrective action; it does not decide verification status.
5. **API/integration** (`backend/app/`) orchestrates crawling and analyzers, applies time/call budgets, verifies corrections, and returns legacy plus structured response fields.
6. **Frontend** (`frontend/src/`) submits the URL and displays the scores, evidence, recommendations, and verification result.

Data flow: browser form → FastAPI analysis endpoint → crawler `PageData` → SEO and AEO analyzers → optional Gemini recommendation → deterministic correction verifier → JSON response → dashboard. Verification works on an isolated in-memory HTML copy; the original page and original score are not modified. Database and infrastructure folders are scaffolding, not dependencies of this analysis flow.

## Patent prototype mechanisms

### Coverage-aware AEO

The seven criteria have weights `20, 20, 20, 20, 5, 5, 5`, for total weight `T = 95`. Let `E` be the total weight of evaluated criteria and `P` the passing evaluated weight:

- **Readiness:** `100 × P / E`; `null` when `E = 0`.
- **Evidence coverage:** `100 × E / 95`; `0` when `E = 0`.
- **Coverage-adjusted score:** `100 × P / 95`; `null` when `E = 0`.

Coverage describes how much criterion weight could be evaluated from retrieved static HTML, not overall page quality, dynamic/browser-rendered content, or confidence that a site is complete.

### Deterministic SEO correction verification

Gemini can propose only three operations: `set_title`, `set_meta_description`, or `insert_h1`, with a rule-matched target and validated plain text. The verifier rejects invalid/mismatched actions, applies valid actions to an isolated HTML copy, re-extracts and reruns the SEO rules, and compares previously passing rules. A result is `verified` only when the failed target passes and no prior passing rule regresses; invalid or regressing actions are `rejected`; unavailable source or unsupported rules are `unverifiable`. The real SEO score is retained separately from the simulated score. A successful simulation is not an edit to the target site and does not guarantee a ranking improvement.

## Tests

Run from the repository root, using the active project virtual environment:

```powershell
python -m pytest -q
python -m pip check
Set-Location frontend
npm run build
npx tsc --noEmit -p tsconfig.json
Set-Location ..
git diff --check
```

Tests use controlled fixtures/mocks; they do not require a Gemini key or make live Gemini calls.

## Demonstration and recorded evidence

With the backend and frontend running, submit each URL in the dashboard:

- [Books to Scrape](https://books.toscrape.com/)
- [MDN HTML](https://developer.mozilla.org/en-US/docs/Web/HTML)
- [Reddit](https://www.reddit.com/)

The report in [docs/patent-validation-results.md](docs/patent-validation-results.md) distinguishes controlled tests, mocked browser/API checks, live URL analysis, and live Gemini validation. Dashboard screenshots are in [docs/screenshots/](docs/screenshots/). The Books correction/AEO screenshots replay the recorded live Gemini response and are explicitly marked; they make no new Gemini request. Results can change as the sites change, and Reddit's observed sparse HTML is not confirmation of access denial.
