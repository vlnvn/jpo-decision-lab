# JPO Decision Lab

A decision-support system for prioritizing pedestrian overpass (*Jembatan Penyeberangan Orang*, JPO) locations for further feasibility assessment in Jatinangor, Indonesia.

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![SQLite](https://img.shields.io/badge/SQLite-Storage-003B57?logo=sqlite&logoColor=white)](https://sqlite.org/)
[![Validation](https://github.com/vlnvn/jpo-decision-lab/actions/workflows/ci.yml/badge.svg?branch=two-file-validation)](https://github.com/vlnvn/jpo-decision-lab/actions/workflows/ci.yml?query=branch%3Atwo-file-validation)

[Live demo](https://jpo-decision-lab-zeta.vercel.app/) · [API documentation](https://jpo-decision-lab-zeta.vercel.app/api/docs) · [Source code](https://github.com/vlnvn/jpo-decision-lab/tree/defense) · [Regression results](https://github.com/vlnvn/jpo-decision-lab/actions/runs/47675060231)

## Overview

The project implements the decision model proposed in our research manuscript, *Model Pendukung Keputusan untuk Memprioritaskan Lokasi Jembatan Penyeberangan Orang di Jatinangor*. It combines hierarchical Fuzzy AHP for criteria weighting with TOPSIS for ranking alternative sites, using explicit measurement provenance and expert judgments.

The default research configuration contains four candidate areas and 14 indicators across five groups: safety, pedestrian demand, accessibility, technical feasibility, and economics. Candidates and subcriteria can be configured within the model's supported limits.

This is a research prototype, not a construction approval system. The demonstration dataset and expert judgments are synthetic; no empirical ranking of actual JPO sites is claimed.

## Features

- Configurable candidates and criteria, geographic boundary checks, and source-attributed landmark references.
- Manual measurements and atomic CSV imports with source, period, and review status.
- Multi-expert Fuzzy AHP with consistency checking and conventional AHP as a comparison.
- TOPSIS ranking, ideal solutions, sensitivity analysis, leave-one-out rank-reversal checks, and Spearman rank correlation.
- Reproducible simulation, manual aggregate observations, stale-result detection, audit history, and CSV/JSON exports.
- Local SQLite persistence and optional PostgreSQL storage.

## Quick start

Requires Python 3.11 or later, Git, and a modern browser. Internet access is required for dependency installation and live basemap services.

### Windows (PowerShell)

```powershell
git clone --single-branch --branch defense https://github.com/vlnvn/jpo-decision-lab.git
cd jpo-decision-lab

py -3 -m venv "$env:USERPROFILE\.jpo-defense-venv"
& "$env:USERPROFILE\.jpo-defense-venv\Scripts\python.exe" -m pip install "fastapi>=0.121,<1" "uvicorn>=0.30,<1" "psycopg[binary]>=3.2,<4" "shapely>=2.1,<3"
& "$env:USERPROFILE\.jpo-defense-venv\Scripts\python.exe" -B -m uvicorn backend:app --host 127.0.0.1 --port 8000
```

### macOS / Linux

```bash
git clone --single-branch --branch defense https://github.com/vlnvn/jpo-decision-lab.git
cd jpo-decision-lab

python3 -m venv "$HOME/.jpo-defense-venv"
"$HOME/.jpo-defense-venv/bin/python" -m pip install "fastapi>=0.121,<1" "uvicorn>=0.30,<1" "psycopg[binary]>=3.2,<4" "shapely>=2.1,<3"
"$HOME/.jpo-defense-venv/bin/python" -B -m uvicorn backend:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Interactive API documentation is available at [/api/docs](http://127.0.0.1:8000/api/docs). Stop the server with `Ctrl+C`.

The local database defaults to `~/.jpo-decision-lab/defense.sqlite3`. It is kept outside the repository, as is the virtual environment. Set `JPO_DATABASE` to override the SQLite path or `JPO_DATABASE_URL` to use a dedicated PostgreSQL database.

## Research workflow

1. Configure candidate locations and criteria; verify the crossing identities and geographic sources.
2. Record or import measurements with their units, sources, and observation periods; review the imported drafts.
3. Enter expert pairwise judgments and resolve incomplete or inconsistent matrices.
4. Calculate Fuzzy AHP weights and TOPSIS rankings; inspect the AHP comparison and sensitivity results.
5. Record and explicitly apply aggregate observations, then recompute and compare the rankings.
6. Export measurements and result snapshots for review.

To try the complete workflow without field data, select **Mulai simulasi** and use seed `202611`. Simulation replaces the current study data; export genuine work first.

## Architecture

```mermaid
flowchart LR
    UI["Frontend"] -->|"HTTP / JSON"| API["FastAPI"]
    API --> DB[("SQLite / PostgreSQL")]
    API --> AHP["Fuzzy AHP / AHP"]
    AHP --> TOPSIS["TOPSIS"]
    TOPSIS --> ROB["Robustness checks"]
    ROB --> API
```

This branch is the canonical application source for local study and hosted execution. The application is organized into two source files rather than separate packages:

| File | Responsibility |
| --- | --- |
| [backend.py](backend.py) | Research catalog, coordinate checks, decision engine, transactions, simulation, and API endpoints |
| [frontend.html](frontend.html) | HTML, CSS, JavaScript, map rendering, data entry, and result visualization |

The same two source files are used locally and for Vercel deployments from the `defense` branch. `pyproject.toml` declares the runtime dependencies and the `backend:app` entrypoint. The [main branch](https://github.com/vlnvn/jpo-decision-lab/tree/main) is retained as a historical development reference with documentation and tests; the validation branch contains the regression suite for the current source.


### Navigating the code

The source uses numbered, collapsible regions. In VS Code, open either source file and use **Fold All** (`Ctrl+K, Ctrl+0`) or search for a section name or function. Expand the section with the gutter arrow. Backend regions follow the research model, mathematics, storage, then API operations. Frontend regions separate markup, styling, API requests, screens, maps, forms, and events. Follow `onAction` → `mutate` → `compute_rankings` → `calculate_weights` → `topsis` to trace a ranking request.

Spearman correlation uses Python's standard-library `statistics.correlation` on average ranks. Fuzzy AHP and TOPSIS remain implemented explicitly so their equations can be inspected. The implementation also uses `statistics.geometric_mean`, `itertools.combinations` and `groupby`, portable SQL `RETURNING`, and Shapely for the authoritative point-in-polygon check. FastAPI manages database transactions through a function-scoped dependency, committing before sending a successful response.


### Source map

| Backend topic | Lines |
| --- | ---: |
| Catalog and provenance | 20–61 |
| Geographic validation | 62–69 |
| Fuzzy AHP, CR, global weights | 70–168 |
| TOPSIS | 169–201 |
| Robustness checks | 202–250 |
| Database and transactions | 251–346 |
| Synthetic simulation | 347–400 |
| FastAPI setup and input schemas | 401–520 |
| Workspace snapshot | 521–563 |
| Workspace endpoints | 564–595 |
| Candidate/criteria configuration | 596–646 |
| Measurements and CSV | 647–729 |
| Expert judgments | 730–773 |
| Ranking orchestration | 774–850 |
| Observations | 851–884 |
| Exports and page serving | 885–919 |
| Embedded GeoJSON | 920–924 |

| Frontend topic | Lines |
| --- | ---: |
| CSS and page skeleton | 18–199 |
| State and utilities | 205–242 |
| API requests | 243–301 |
| Overview | 302–316 |
| Measurements | 317–356 |
| Expert judgments | 357–421 |
| Ranking | 422–439 |
| Observations | 440–462 |
| History and render | 463–502 |
| Map | 503–689 |
| Dialogs and forms | 690–827 |
| Event dispatch | 828–922 |
| Startup | 923–945 |

### Decision model

The implemented pipeline uses Saaty's pairwise comparison scale, triangular fuzzy numbers, and Buckley's fuzzy geometric mean. Complete individual judgment matrices are accepted when their modal crisp consistency ratio is at most 0.10 (within numerical tolerance). Expert judgments are aggregated with equal contribution. Centroid defuzzification and normalization yield local weights; multiplying local weights by parent-group weights yields the global weights.

TOPSIS uses vector normalization, weighted benefit/cost ideal solutions, Euclidean distances, and relative closeness scores. Robustness checks perturb group weights by ±10%, compare conventional AHP weights under the same TOPSIS model, and examine rank reversal when removing alternatives.

| Concept | Backend function |
| --- | --- |
| TFN and reciprocal matrices | `tfn`, `judgment_matrix` |
| Consistency ratio | `consistency`, `level_status` |
| Buckley and global weights | `fuzzy_level_weights`, `calculate_weights` |
| Ranking | `topsis`, `compute_rankings` |
| Robustness | `sensitivity`, `leave_one_out`, `spearman` |
| Storage and validation | `connect`, `validate_measurement`, `import_measurements` |
| Simulation and observations | `demo_reset`, `observe`, `apply_observation` |

For detailed method choices and geographic provenance, see the historical development branch's [method documentation](https://github.com/vlnvn/jpo-decision-lab/blob/main/docs/METHOD.md) and [geographic source notes](https://github.com/vlnvn/jpo-decision-lab/blob/main/docs/GEO_SOURCE.md).

## Validation and limitations

The regression suite covers 87 tests in the [validation run](https://github.com/vlnvn/jpo-decision-lab/actions/runs/47675060231), including mathematical cases, API and transaction tests, PostgreSQL integration, browser interactions, responsive layouts, and embedded GeoJSON equivalence. Tests are maintained outside this minimal branch.

- Passing software tests does not establish empirical accuracy. Field measurements and independent expert review are still required.
- The generalized HDX/BPS 2020 boundary and reference landmarks are not legal survey boundaries or verified crossing sites.
- Manual observation input does not imply a live camera or IoT integration.
- The public demo uses temporary storage unless external PostgreSQL is configured. This single-workspace prototype has no authentication or user isolation; do not submit sensitive research data to it.

## Acknowledgments

Developed as a group research project in Informatics Engineering, Universitas Padjadjaran.

Built with Python, FastAPI, Pydantic, SQLite, psycopg, Shapely, Leaflet, MapLibre GL, OpenFreeMap, and OpenStreetMap. Geographic data attribution and research references are documented in the source and historical development branch.
