# Fine-grained climate vulnerability mapping — France

*[Version française](README.fr.md)*

A data pipeline that maps **vulnerability to climate change at 200 m resolution** (INSEE grid
cells) across **metropolitan France and Corsica**, built entirely from **open public data**.
Future climate is treated as a **distribution** (an ensemble of projections), not a single value,
so every map comes with a measure of how much the climate models agree.

## Status

The **heat pilot** runs end to end at national scale and is deployed in a staging environment:

- **2,287,884 grid cells** across the 96 departments, at the **+2.7 °C** warming level of the French
  national adaptation trajectory (TRACC, roughly 2050).
- Chain: 200 m grid → heat hazard → index computed member by member → PostGIS + Martin
  (vector tiles generated on the fly, with levels of detail from region down to the 200 m cell)
  → MapLibre web explorer (~19 indicators across 4 blocks, filters on distributions, CSV export).
- **Weight sensitivity analysis** completed (see below).
- A second hazard layer, **summer groundwater recharge** (Explore2 hydrological projections,
  median over 17 members, downloaded automatically), is implemented as a standalone layer.

**Main known limitation:** the ensemble machinery (per-member index, quantiles, inter-member
agreement) is in place, but the heat hazard currently uses **a single climate member**: the full
17-member DRIAS dataset requires a manual download (account and order form, no API), so the
heat distribution is still degenerate.

## Method

Risk is decomposed following the IPCC framework:

> **Risk = Hazard × Exposure × Vulnerability**, where
> **Vulnerability = Sensitivity × (lack of) Adaptive capacity**.

All layers are brought onto a **common grid**, the INSEE 200 m cell, the finest level at which open
socio-economic data (Filosofi) exists. The core difficulty is reconciling very different
resolutions: climate projections at ~8 km, socio-economic data at 200 m, buildings at object level
(zonal statistics, building-to-cell aggregation, spatial joins).

Key design rules:

- **Propagate the ensemble, not the mean.** The index is computed for each climate member, then
  summarised per cell (median, P10, P90). Threshold indicators such as hot days are non-linear,
  so averaging members before computing the index would bias the result.
- **Always two outputs:** a *level* map (median) and a *robustness* map (inter-member agreement).
- **Keep layers separable:** hazard, exposure, sensitivity and adaptive capacity sub-indices are
  kept alongside the composite score.
- **Show uncertainty:** cells where INSEE imputes data (fewer than 11 households) are flagged, and
  the vintage of every source is documented.
- **Explicit weights:** all weights live in [`config/weights.yaml`](config/weights.yaml), never in
  code.

### Indicators (heat pilot)

| Block | Indicators |
|---|---|
| Hazard | Number of very hot days (DRIAS, per climate member) |
| Exposure | Population; density of facilities housing vulnerable people (care homes, FINESS) |
| Sensitivity | Share of people aged 65+, energy-inefficient dwellings (EPC F/G, BDNB), poverty rate, single-person households, apartment buildings, housing built before 1945 and in 1945–70, social housing, children under 6, single-parent families, large households |
| Adaptive capacity | Tree cover, vegetation, water surfaces, home ownership (mitigating); impervious surfaces (aggravating) |

### Weight sensitivity

Weights are a normative choice, so the analysis replays the actual index composition on all
2.29 M cells with perturbed weights (300 draws) and measures Spearman's ρ and the overlap of the
most vulnerable 10 % of cells:

- **Equal weights vs. reference:** ρ = 0.989, with 86 % of the top decile in common. The index is
  robust around the reference weighting.
- **The balance between the 4 blocks is the dominant lever:** with arbitrary block weights, the
  top decile overlap drops to 57 % (median).
- Most influential indicators: tree cover, home ownership, impervious surfaces. Population and
  care-facility density have no influence on the ranking.

Details: [`docs/sensibilite_poids.md`](docs/sensibilite_poids.md) (in French).

## Architecture

```
Open data sources
    │  ingestion + normalisation, one connector per source
    ▼
Geospatial build, partitioned by department (GeoPandas / GeoParquet, rasterio, xarray)
    ▼
LONG table  (cell × hazard × horizon × member)        ← the ensemble lives here (Parquet)
    │  DuckDB: per-member index, quantiles, agreement
    ▼
Served table, collapsed (median / P10 / P90 / agreement + sub-indices)
    ├─► PostGIS + Martin (MVT tiles on the fly, LOD) ─► MapLibre explorer
    └─► tippecanoe → PMTiles (offline fallback)
```

- Each step is **idempotent** and can be replayed **per department**; the national product is
  computed in tiles to fit in memory.
- **S3 (MinIO)** is the source of truth for data; the local `data/` folder is disposable.
- **Reproducible runs:** Docker image with dependencies frozen by `uv.lock` and a pinned
  `tippecanoe` build.

## Data sources

All open data, mostly under the French Etalab open licence:

- **INSEE Filosofi** 200 m grid (population, age structure, income, housing)
- **DRIAS** climate projections (Météo-France, TRACC-2023 ensemble)
- **Explore2 / DRIAS-Eau** hydrological projections (Recherche Data Gouv API)
- **BDNB** national building database (CSTB, open subset only)
- **IGN**: OCS GE land cover, Admin Express and IRIS boundaries
- **FINESS** health and social care facilities

## Engineering

- Python with `uv`, `ruff` (lint + format), `pytest` (39 tests), `make` targets for each step.
- The project is developed in a **private working repository**; this public repository is a
  **snapshot** of it, without history or CI. There, every change goes through a pull request with
  blocking CI (ruff, pytest with coverage, gitleaks secret scanning, trivy vulnerability scanning),
  then a container image build and a **GitOps** deployment (Kustomize overlay, ArgoCD) to a staging
  environment on a Kubernetes data platform. See [`docs/DEPLOY-CONTRACT.md`](docs/DEPLOY-CONTRACT.md).
- [`CLAUDE.md`](CLAUDE.md) holds the project's working rules; it also serves as instructions for
  the AI coding assistant (Claude Code) used during development, with every change reviewed through
  a pull request and CI.

## Getting started

```bash
uv sync --extra dev        # install the environment
make help                  # list pipeline targets
make test                  # run the tests
```

Pipeline steps (per department or national):

```bash
make grid       # 200 m national grid, partitioned by department
make hazard     # heat hazard per climate member → long table
make indics     # static indicators (exposure / sensitivity / adaptive capacity)
make index      # index composition + inter-member quantiles + robustness
make export     # PMTiles (offline fallback)
make serve      # local PostGIS + Martin stack; `make load DEP=XX` to load a department
```

DRIAS data must be downloaded manually from the DRIAS portal and placed in `data/raw/drias/`
(account required, no API). With Docker:

```bash
docker compose build
docker compose run --rm pipeline make test
docker compose run --rm pipeline make grid DEP=31
```

## Repository layout

```
config/    sources catalogue (sources.yaml) and index weights (weights.yaml)
src/       one module per step: grid, ingestion, hazard, zonal, index, aggregate, export, serve, analysis
sql/       PostGIS schema and the zoom-routed tile function used by Martin
martin/    Martin tile server configuration
web/       MapLibre explorer
tests/     pytest suite
docs/      design documents (in French)
```

## Documentation

Detailed documents and code comments are in French:

- [`docs/PROJECT.md`](docs/PROJECT.md): full design document (scope, data catalogue, method,
  architecture, roadmap)
- [`docs/sensibilite_poids.md`](docs/sensibilite_poids.md): weight sensitivity analysis
- [`docs/DEPLOY-CONTRACT.md`](docs/DEPLOY-CONTRACT.md) and [`docs/RUNBOOK.md`](docs/RUNBOOK.md):
  deployment contract and runbook
