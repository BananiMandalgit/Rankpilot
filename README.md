# RankPilot

RankPilot is a development prototype for single-page SEO and AEO analysis. It currently fetches one HTTP/HTTPS page, extracts basic page data, calculates deterministic SEO/AEO scores, and can optionally request SEO recommendations from Gemini.

## Purpose

The prototype does not yet support multi-page crawling, JavaScript-rendered pages, persistence, authentication, or page-element highlighting. Keep the API bound to localhost: URL-fetch SSRF protections are not complete, so do not expose the crawler publicly.

## Technology Stack

- Frontend: React, TypeScript, Tailwind CSS, React Router, Axios, Recharts
- Backend: FastAPI, Pydantic, SQLAlchemy
- Database: PostgreSQL
- Infrastructure: Docker, Redis
- Crawler: Playwright, BeautifulSoup
- AI services: Gemini, Groq, Ollama placeholders for later integration

## Repository Structure

- `frontend/` - React application shell
- `backend/` - FastAPI application shell
- `crawler/` - crawler module skeleton
- `ai/` - AI service module skeleton
- `database/` - database structure placeholder
- `docs/` - project documentation scaffold
- `tests/` - test suite scaffold

## Local Development Setup

1. Clone the repository.
2. Create a Python virtual environment and install the root requirements.
3. Run the backend from the repository root.
4. Install frontend dependencies and run the React app.

## Git Branch Workflow

- Do not work directly on `main`.
- Create feature branches such as `feature/frontend` or `feature/backend`.
- Keep changes small and focused.
- Open a pull request before merging.
- Ask for review before merging into `main`.

## Clone The Repository

```powershell
git clone <repository-url>
cd Rankpilot
```

## Environment Files

Copy the example files before starting local work:

```powershell
Copy-Item .env.example .env
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

## Run The Frontend

```powershell
cd frontend
npm ci
npm run dev
```

## Run The Backend

From the repository root in a new PowerShell terminal:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --app-dir backend --reload
```

Run the backend command with the repository root as the current directory. The crawler and SEO packages are top-level siblings of `backend/`.

The Gemini integration is optional. Set `GEMINI_API_KEY` in the backend process environment to enable it; never commit a real key. Without it, analysis continues without AI recommendations.

## Optional Local Infrastructure

```powershell
docker compose up -d
```

PostgreSQL and Redis are not required for the current analysis endpoint.

## Verify The Application

- Open the frontend at `http://localhost:5173`.
- Check the backend health endpoint at `http://localhost:8000/api/v1/health`.
- Run the Python tests from the repository root with `python -m pytest -q`.
- Check the frontend build with `cd frontend; npm run build`.
- Check TypeScript with `cd frontend; npx tsc --noEmit`.

## Notes

- Do not run this URL-fetching API on a public interface until SSRF protections are implemented.
- `GEMINI_API_KEY` is optional and is never needed for the automated test suite.
