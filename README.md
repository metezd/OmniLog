<div align="center">

# OmniLog

**Every story, choice & chapter.**

One place to track, rate and review your games, TV series and movies, chapter by chapter.

[**Live demo**](https://omnilog-web.onrender.com/) · [Features](#features) · [Quick start](#quick-start) · [Documentation](#documentation)

<sub>CMPE 331 Software Engineering Concepts, Fall 2026-2027</sub>

</div>

---

<!--
  Screenshots: save the images under docs/images/ with these names,
  or change the paths below.
-->

<p align="center">
  <img src="docs/images/landing.png" alt="OmniLog landing page" width="85%">
</p>

## What is OmniLog?

OmniLog is a cross-media tracking and journaling app. Instead of keeping one app for games, another for series and a third for movies, you keep everything in a single library. You can go deeper than "watched" or "played": rate individual episodes and chapters, log how long you played, and remember the choices you made in branching stories.

## Features

| | |
|---|---|
| **Unified library** | Games, series and movies in one place, with status filters and 1-10 ratings. |
| **Episode and chapter tracking** | Rate each episode or chapter (1-5), log playtime and save your decision paths. |
| **All-in-one search** | Find titles quickly. Results come from IGDB and TMDB and are cached with Redis. |
| **Custom lists and diary** | Build your own themed lists and follow a chronological log of your activity. |
| **Recommendations** | Embedding-based suggestions across media types, with a popularity fallback. |
| **Spoiler shield** | Reviews that reveal the plot are flagged automatically. |
| **Insights dashboard** | Genre breakdown, rating trends and total playtime. |

<p align="center">
  <img src="docs/images/library.png" alt="Library" width="48%">
  <img src="docs/images/title-details.png" alt="Title details with chapters and decisions" width="48%">
</p>
<p align="center">
  <img src="docs/images/recommendations.png" alt="Recommendations" width="48%">
  <img src="docs/images/stats.png" alt="Statistics dashboard" width="48%">
</p>

## Architecture

```mermaid
flowchart LR
    UI["Next.js Frontend<br/>React, TypeScript, Tailwind"]

    subgraph Backend["FastAPI Backend"]
        GW["API Gateway and Auth (JWT)"]
        J["Journal"]
        C["Catalog"]
        E["Episodic Logging"]
        AI["AI Engine"]
        S["Analytics"]
    end

    PG[("PostgreSQL")]
    R[("Redis")]
    EXT["IGDB · TMDB · OpenAI"]

    UI -->|REST| GW
    GW --> J & C & E & AI & S
    J & E & S & C & AI --> PG
    S & C --> R
    C & AI --> EXT
```

## Tech stack

- **Frontend:** Next.js, React, TypeScript, Tailwind CSS
- **Backend:** FastAPI (Python), Alembic migrations, JWT authentication
- **Data:** PostgreSQL (with embeddings), Redis cache
- **External services:** IGDB (games), TMDB (series and movies), OpenAI (spoiler detection and embeddings)
- **Tooling:** Docker Compose, GitHub Actions, pytest, Vitest, SonarQube

## Quick start

**1. Start PostgreSQL and Redis**

```bash
docker compose up -d
```

**2. Run the backend** (http://localhost:8000)

```bash
cd backend
cp .env.example .env        # set SECRET_KEY (32+ characters)
python -m venv .venv
source .venv/bin/activate
pip install --require-hashes -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

**3. Run the frontend** (http://localhost:3000)

```bash
cd frontend
npm install
npm run dev
```

> Set `IGDB_CLIENT_ID=public` and `TMDB_API_KEY=public` in `backend/.env` for a keyless demo mode that uses Steam, TVMaze and Wikidata instead.

**Tests**

```bash
python -m pytest tests -v     # backend
cd frontend && npm test       # frontend
```

## Documentation

| | |
|---|---|
| [Deployment](docs/deployment.md) | Docker and Render setup |
| [Testing](docs/tests/software-testing-report.md) | Test report, coverage and traceability |
| [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) | Project rules and history |

## License

Released under the [AGPL-3.0](LICENSE) license.
