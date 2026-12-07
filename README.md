# JPO Decision Lab

A research decision-support system for prioritizing pedestrian overpass (*Jembatan Penyeberangan Orang*, JPO) locations in Jatinangor, Indonesia, using hierarchical Fuzzy AHP and TOPSIS.

[![Validation](https://github.com/vlnvn/jpo-decision-lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vlnvn/jpo-decision-lab/actions/workflows/ci.yml?query=branch%3Amain)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Leaflet](https://img.shields.io/badge/Leaflet-1.9.4-199900?logo=leaflet&logoColor=white)](https://leafletjs.com/)

[Live demo](https://jpo-decision-lab-zeta.vercel.app/) · [API documentation](https://jpo-decision-lab-zeta.vercel.app/api/docs) · [Validation runs](https://github.com/vlnvn/jpo-decision-lab/actions)

## Overview

The default research configuration uses four candidate areas and 14 indicators within five groups: safety, pedestrian demand, accessibility, technical feasibility, and economics. The application supports configurable alternatives and subcriteria, source-attributed measurements and CSV imports, expert pairwise judgments, Fuzzy AHP weights, TOPSIS rankings, sensitivity analysis, rank-reversal checks, Spearman correlation, manual observations, and result exports.

The default catalog is not an observed dataset. The synthetic demonstration is reproducible but does not establish actual Jatinangor rankings or construction feasibility.

## Quick start

Requires Python 3.11 or later, Git, and a modern browser.

```powershell
git clone --branch main https://github.com/vlnvn/jpo-decision-lab.git
cd jpo-decision-lab
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn api.index:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). API documentation is available at [/api/docs](http://127.0.0.1:8000/api/docs). Stop the server with Ctrl+C.

On Linux/macOS, create the environment with `python3 -m venv .venv`, then use `.venv/bin/python` in place of the Windows Python executable.

## Architecture

```mermaid
flowchart LR
    UI["Browser · HTML/CSS/JS"] <-->|"HTTP / JSON"| API["FastAPI routers"]
    API <--> DB[("SQLite / PostgreSQL")]
    API --> AHP["Fuzzy AHP"]
    AHP --> TOPSIS["TOPSIS"]
    TOPSIS --> CHECK["Robustness checks"]
    CHECK --> API
    API --> MAP["Shapely · GeoJSON"]
```

### Repository layout

```text
api/index.py                    # FastAPI entrypoint and static assets
server/
  catalog.py                    # Research criteria and sources
  database.py                   # SQL schema, transactions, persistence
  schemas.py                    # Pydantic validation
  simulation.py                 # Seeded synthetic data
  snapshot.py                   # Workspace readiness, data hashes, history
  fuzzy_ahp/weights.py           # TFNs, CR, Buckley, hierarchical weights
  topsis/ranking.py              # Normalization, ideals, distances, scores
  topsis/robustness.py           # Sensitivity, rank reversal, Spearman
  map/geometry.py                # Shapely point-in-polygon validation
  routes/                        # FastAPI feature-specific endpoints
    workspace.py                 # Candidate and criterion management
    measurements.py              # Measurements and CSV import
    experts.py                   # Pairwise judgments
    ranking.py                   # Full decision pipeline
    observations.py              # Apply manual aggregate observations
    exports.py                   # CSV, JSON and HTML response
web/
  index.html                     # Page shell
  styles/base.css                # Shared design
  js/                            # State, API, screen views, forms, events
  map/                           # Map rendering and styling
  data/jatinangor.geojson         # Versioned geographic reference asset
tests/                           # Automated regression tests
docs/                            # Research and development notes
requirements.txt                 # Runtime dependencies
vercel.json                      # Deployment configuration
```

The runtime uses FastAPI, Pydantic, SQLite/psycopg, Shapely, Python standard-library mathematics, Leaflet and MapLibre. The browser uses small deferred scripts in a defined order and shared lexical state, without a bundler or additional UI framework. Application source is guarded by a regression test requiring fewer than 2,000 physical lines across `api/`, `server/` and `web/` (Python, HTML, CSS and JavaScript). Tests, documentation, tooling, and geographic data assets are separate from that count.

### Where to find the code

| Concept | File / function |
| --- | --- |
| Catalog and benefit/cost | [server/catalog.py](server/catalog.py) |
| TFN and reciprocal matrices | [weights.py](server/fuzzy_ahp/weights.py) · `tfn`, `judgment_matrix` |
| Consistency Ratio | [weights.py](server/fuzzy_ahp/weights.py) · `consistency` |
| Buckley and global weights | [weights.py](server/fuzzy_ahp/weights.py) · `fuzzy_level_weights`, `calculate_weights` |
| TOPSIS | [ranking.py](server/topsis/ranking.py) · `topsis` |
| Robustness checks | [robustness.py](server/topsis/robustness.py) |
| Ranking endpoint | [routes/ranking.py](server/routes/ranking.py) · `compute_rankings` |
| Database transactions | [database.py](server/database.py) · `connect`, `transaction` |
| Measurement validation and import | [routes/measurements.py](server/routes/measurements.py) |
| Map and verified coordinates | [geometry.py](server/map/geometry.py), [map.js](web/map/map.js) |
| Frontend request and rendering | [api.js](web/js/api.js), [render.js](web/js/render.js) |
| Frontend forms and user actions | [forms.js](web/js/forms.js), [events.js](web/js/events.js) |

Follow `onAction()` → `mutate()` → `request()` → `compute_rankings()` → `calculate_weights()` → `topsis()` → `payload()` → `render()` to trace a ranking request.

## Research workflow

1. Configure candidate sites and criteria; confirm the candidate identities and geographic sources.
2. Enter or import measurements, including sources, units and observation periods. Review imported drafts.
3. Enter expert pairwise judgments. Every matrix must be complete with modal crisp CR ≤ 0.10 (within numerical tolerance).
4. Calculate hierarchical Buckley Fuzzy AHP weights and vector-normalized TOPSIS rankings.
5. Review conventional AHP comparison, group-weight sensitivity ±10%, leave-one-out rank reversal and historical Spearman correlation.
6. Record aggregate observations, explicitly apply them, and rerun the ranking. Export snapshots for review.

To demonstrate without field data, select **Mulai simulasi** and use seed `202611`. Simulation replaces the current research data; export any real work first.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest tests -q
```

The GitHub Actions suite also tests PostgreSQL against a disposable CI database. Browser tests cover responsive layouts and complete data-to-ranking interactions using local fixtures, not external map tile availability. Older files under `docs/` may describe historical layouts; this README is the current source map.

## Storage and limitations

Local SQLite defaults to `~/.jpo-decision-lab/defense.sqlite3` (retained for compatibility with the prior local edition). Set `JPO_DATABASE` to choose a different local path or `JPO_DATABASE_URL` for a dedicated PostgreSQL database. Vercel uses temporary SQLite when no PostgreSQL DSN is configured. Export before instance changes.

- Software tests do not demonstrate empirical accuracy. Independent expert review and field data are still required.
- The HDX/BPS 2020 generalized boundary and landmark references are not verified construction coordinates or legal boundaries.
- Observations are manual aggregates, not live camera/IoT data.
- The prototype has one workspace and no authentication or user isolation. Never submit sensitive research data to the public demo.

See [method notes](docs/METHOD.md), [field validation protocol](docs/FIELD_VALIDATION.md), and [security limitations](SECURITY.md).

## Acknowledgments

Developed as a group research project in Informatics Engineering, Universitas Padjadjaran. Geographic references and methodological sources are included in the research catalog and documentation.
