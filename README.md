# CreaseClear

**Cricket-ground air-quality intelligence for WeMakeDevs Winter Hacks 2026.**

CreaseClear tells coaches, players, and ground managers *when and where* to practice outdoors — not just "is the air bad today", but "is the 06:00–08:00 window at this specific ground safe enough for high-intensity bowling tomorrow?" It combines verified ground and monitoring-station registries, live model forecasts, and confidence-aware scoring into per-session, per-window GO / CAUTION / HOLD / UNVERIFIED recommendations.

## Problem

Air-quality apps report a single city-level AQI number. Cricket practice is different: intensity matters (a full match simulation is not light drills), timing matters (06:00 and 17:00 can differ sharply), and location matters (two grounds in the same city can sit on opposite sides of a pollution gradient). Generic AQI feeds don't answer the question a coach actually asks: *"Can my squad train at Green Park on Tuesday morning?"*

## Live deployment

| | |
|---|---|
| **Dashboard** | https://creaseclear-frontend.amplify.app |
| **API** | https://7p84jomf8g.execute-api.ap-south-1.amazonaws.com |
| **Region** | `ap-south-1` (Mumbai) |

API endpoints:

- `GET /recommendations?session=<alias>&date=YYYY-MM-DD&window=<WINDOW_ID>&data_mode=<LIVE|CACHED|SIMULATED>`
- `POST /demo/stale-station` — read-only demonstration of stale-evidence invalidation (does not modify stored records)

## Key differentiators

- **Evidence-typed scoring.** Every reading carries an explicit `evidence_type` — `OBSERVATION`, `MODEL_FORECAST`, or `SIMULATED`. Forecasts are scored through a dedicated forecast path and are never passed off as physical station observations.
- **Honest provenance.** Each recommendation records provider, model, retrieval timestamp, forecast validity window, and AQI standard (`US_EPA_AQI_PM2.5`). Model grid points keep IDs like `open-meteo-cams-<lat>,<lon>` — they are never labelled as stations.
- **Confidence-aware ranking.** `effective_aqi = estimated_aqi + confidence_penalty` lets well-evidenced windows outrank nominally cleaner but poorly evidenced ones.
- **Fail-safe honesty.** Expired forecasts and stale observations are invalidated at API read time and returned as `UNVERIFIED` with `STALE_DATA` / `NO_VALID_DATA` flags — never silently served as current.
- **Verified registry.** Grounds and stations are matched by actual Haversine distance (≤ 25 km) against verified coordinates — no city-name matching, no fabricated locations.

## Dashboard features

- Session picker (`FULL_MATCH_SIM`, `HIGH_INTENSITY`, `LIGHT_DRILLS`) and practice-date selector, including **future dates** (recommendations are generated for every date covered by forecast persistence).
- Best-recommendation hero card with verdict, effective AQI, confidence, and a plain-language explanation.
- Ground comparison and window-comparison views across all registered grounds.
- Station-evidence panel showing contributing stations, distance, and freshness.
- Captain advisory summary and a stale-station demonstration that visualizes how stale evidence degrades confidence and verdicts.
- LIVE / CACHED / SIMULATED data-mode badge; bundled mock fixtures are used only when `VITE_API_URL` is unset or the API is unreachable (and can be fully disabled with `VITE_USE_MOCK=false`).

## Scoring methodology

### Estimated AQI vs. Effective AQI

- **`estimated_aqi`** — distance- and freshness-weighted aggregate of valid AQI evidence for a `(ground, window)` pair.
- **`effective_aqi`** — internal decision-support ranking score: `estimated_aqi + confidence_penalty`.

| Confidence | Penalty |
| --- | --- |
| `HIGH` | 0 |
| `MEDIUM` | 15 |
| `LOW` | 30 |

`effective_aqi` is **not an official or regulatory AQI** — it is an internal ranking score. `confidence_percentage` is a deterministic operational heuristic based on freshness, station count, and agreement — **not a statistically calibrated probability**. Session thresholds and penalties are prototype engineering assumptions, not medically validated limits; a `GO` verdict is an operational indicator, not medical clearance.

### Sessions, windows, verdicts

Three session intensities with configurable AQI thresholds (`caution_aqi` / `hold_aqi`):

| Session | CAUTION ≥ | HOLD ≥ |
| --- | --- | --- |
| `FULL_MATCH_SIM` | 100 | 150 |
| `HIGH_INTENSITY` | 125 | 175 |
| `LIGHT_DRILLS` | 150 | 200 |

Candidate practice windows (resolved in each ground's IANA timezone, default `Asia/Kolkata`):

| Window | Local time |
| --- | --- |
| `EARLY_MORNING` | 06:00–08:00 |
| `MORNING` | 08:00–10:00 |
| `EVENING` | 16:00–18:00 |

Verdicts: `GO`, `CAUTION`, `HOLD`, `UNVERIFIED`. Ranking tiers: eligible (`GO`/`CAUTION`) ordered by `effective_aqi`, then `HOLD`, then `UNVERIFIED`.

## Data sources

| Source | Type | Status |
| --- | --- | --- |
| **Open-Meteo / CAMS** | `MODEL_FORECAST` | **Live.** Global atmospheric-composition forecasts; PM2.5 converted to US EPA AQI, labelled `aqi_standard=US_EPA_AQI_PM2.5` (not CPCB AQI). |
| **CPCB OGD (data.gov.in)** | `OBSERVATION` | Adapter implemented; **not yet operational** — requires a registered API key and the feed returns per-pollutant rows rather than station AQI. |
| **Deterministic scenarios** | `SIMULATED` | Always labelled; used for demos and offline fallback only. |

### Forecasts vs. observations

- Model forecasts carry `provider`, `model`, `retrieved_at`, `forecast_valid_from/until`, and `vintage_at`. Open-Meteo does not expose CAMS initialization time, so the vintage is honestly recorded as the **retrieval time** and governed by a 12-hour retrieval-age policy — retrieval time is never represented as verified model issue time.
- Forecast confidence is **capped at MEDIUM** — model grid output is not a physical station observation.
- Physical station observations (when the CPCB feed is enabled) go through distance/temporal weighting with a 3-hour freshness cutoff and station-disagreement detection — semantics that do not apply to forecasts.

## AWS architecture

```mermaid
flowchart LR
    User([Coach / Player]) -->|HTTPS| Amplify["AWS Amplify<br/>creaseclear-frontend.amplify.app"]
    Amplify -->|GET /recommendations<br/>POST /demo/stale-station| APIGW["API Gateway<br/>HTTP API (CORS)"]
    APIGW --> ApiLambda["Lambda: api<br/>Python 3.12"]
    ApiLambda --> RecTable[("DynamoDB<br/>ground-recommendations")]
    ApiLambda --> SnapTable[("DynamoDB<br/>station-snapshots")]

    EB["EventBridge<br/>rate(15 minutes)"] --> IngestLambda["Lambda: ingest-and-score"]
    IngestLambda -->|forecast requests| OpenMeteo["Open-Meteo API<br/>(CAMS global forecasts)"]
    IngestLambda -->|observations, when keyed| CPCB["data.gov.in CPCB OGD"]
    IngestLambda --> GroundsTable[("DynamoDB<br/>grounds")]
    IngestLambda --> ForecastTable[("DynamoDB<br/>forecast-snapshots")]
    IngestLambda --> RecTable
    IngestLambda --> SnapTable

    ApiLambda -.->|logs| CW["CloudWatch Logs"]
    IngestLambda -.->|logs| CW
```

## AWS services

| Service | Responsibility |
| --- | --- |
| **AWS Amplify** | Hosts the React dashboard (manual prebuilt deploy of `frontend/dist`). |
| **API Gateway (HTTP API)** | Public REST surface with CORS for the Amplify origin and localhost. |
| **Lambda** | `api` — recommendation queries + stale-station demo; `ingest-and-score` — scheduled provider ingestion, scoring, persistence. Python 3.12, defined in `template.yaml` (AWS SAM). |
| **DynamoDB** | 4 on-demand tables: `grounds`, `station-snapshots`, `ground-recommendations`, `forecast-snapshots`. Deterministic record IDs make re-ingestion idempotent. |
| **EventBridge** | Triggers ingestion every 15 minutes. |
| **Secrets Manager** | Optional `cpcb-api-key` secret for the observation provider (env var fallback supported; no keys in source). |
| **CloudWatch Logs** | Lambda execution logs for both functions. |

## Technology stack

- **Frontend**: React 19, Vite 6, TypeScript, Tailwind CSS v4, lucide-react icons.
- **Backend**: Python 3.12, AWS SAM (`template.yaml`), boto3, zoneinfo.
- **Data**: Amazon DynamoDB (PAY_PER_REQUEST), API Gateway HTTP API.
- **External**: Open-Meteo forecast API (free, attribution required); data.gov.in CPCB OGD API (key required).

## Repository structure

```text
creaseclear/
├── backend/
│   ├── src/
│   │   ├── handlers/          # api.py, ingest_and_score.py (Lambda entry points)
│   │   ├── models/            # scoring.py, registry.py (domain models)
│   │   ├── services/
│   │   │   ├── providers/     # open_meteo.py, cpcb_ogd.py adapters
│   │   │   ├── ingestion.py   # provider orchestration, station matching, dedupe
│   │   │   ├── window_scoring.py, scoring_engine.py, weighting.py,
│   │   │   │   freshness.py, disagreement.py, session_ranking.py, ...
│   │   │   ├── registry.py    # verified pilot grounds/stations + distance matching
│   │   │   ├── ground_seed.py # idempotent pilot-registry seeder
│   │   │   └── dynamodb_repository.py
│   │   └── utils/
│   ├── tests/                 # pytest suite (127 tests)
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/        # dashboard UI (sidebar, cards, tables, evidence)
│   │   ├── lib/               # apiClient.ts, dataSource.ts, mockData.ts
│   │   └── types/api.ts       # API contract types
│   ├── .env.example           # VITE_API_URL, VITE_USE_MOCK
│   └── package.json
├── template.yaml              # AWS SAM template (single source of infra)
└── README.md
```

## Local setup

### Backend

```bash
cd backend
pip install -r requirements.txt
python -m pytest tests/        # run the test suite
```

### Frontend

```bash
cd frontend
npm install
# create .env.local (never commit real values):
#   VITE_API_URL=https://7p84jomf8g.execute-api.ap-south-1.amazonaws.com
#   VITE_USE_MOCK=false        # optional: disable mock fallback entirely
npm run dev                    # http://localhost:5173
```

`VITE_USE_MOCK` semantics: unset/anything-but-`false` allows mock fixtures as fallback; `false` means the live API is required and failures surface as errors.

### AWS deployment (SAM)

```bash
sam build
sam deploy --guided --region ap-south-1
```

Then seed the verified ground registry (idempotent — safe to re-run):

```bash
cd backend
GROUNDS_TABLE=creaseclear-grounds python -m src.services.ground_seed
```

Optional: create Secrets Manager secret `<stack>-cpcb-api-key` (or set `DATA_GOV_IN_API_KEY`) to enable CPCB observation ingestion. Without it, the scheduled job reports the missing key and forecast ingestion continues unaffected.

## Testing

```bash
cd backend
python -m pytest tests/ -v     # 127 tests
```

Coverage includes evidence-type separation, forecast issue-vs-valid time handling, confidence capping, station dedupe/freshness, registry validation and distance matching, provider adapters (mocked HTTP), ingestion orchestration, deduplication, stale-evidence invalidation, expired forecasts, future-date recommendations, API date filtering, and Lambda handler integration. Provider HTTP calls are mocked — no AWS credentials or live network access required.

## Limitations & responsible use

- **Forecasts are model output.** CAMS grid-cell values are `MODEL_FORECAST` evidence, not station observations; Open-Meteo does not expose model initialization time, so vintage = retrieval time under a 12-hour retrieval-age policy.
- **AQI standard.** Forecast AQI is US EPA AQI derived from PM2.5 (`US_EPA_AQI_PM2.5`), not the CPCB national AQI. Do not compare it directly with CPCB-app readings.
- **CPCB observations not live.** The OGD adapter exists but is not operational in production (API key + AQI derivation pending).
- **Horizon.** Forecast persistence covers ~3 days ahead; dates beyond coverage honestly return `UNVERIFIED`.
- **Heuristics, not calibration.** Confidence percentages, penalties, and session thresholds are prototype engineering assumptions — not medically validated and not statistically calibrated.
- **Not medical advice.** Verdicts are operational decision-support indicators. Individuals with respiratory conditions should consult health guidance and official AQI sources.
