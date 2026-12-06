# Localytics

**Find a home, and a neighbourhood, that fit your priorities.**

Localytics puts homes in **Delhi and Gurugram** on one map, with rents and prices, neighbourhood scores built from nearby transport, schools, healthcare, green spaces and air quality, PM2.5 readings and school profiles. You can search by the smallest bedroom you can live with, your budget and amenities, then weigh up the neighbourhoods around what is left.

> An area score describes the available evidence and your preferences. It is not an official liveability rating, an official AQI, or a guarantee that a location is suitable for housing.

## What you can do

- **Find homes:** 4,787 buildings on one map: 2,561 Gurugram housing societies with Magicbricks buy and rent medians, and 2,226 Delhi apartment buildings, colonies and residential areas with locality rents. Filter by bedroom size, BHK, budget, amenities and what is nearby. The city picker switches between Delhi NCR (both), Gurugram and Delhi.
- **Score neighbourhoods:** set the importance of ten factors (air quality, bus and metro, schools, hospitals, parks, gyms, malls, EV charging, airport, workplace distance) and see how 1 km grid cells across Delhi and Gurugram rank. Download the ranking as CSV.
- **Colour the map by PM2.5** from the nearest monitor, with the reading's age.
- **Ask the advisor:** describe what you need in a sentence and see the best areas (needs a Gemini or Anthropic API key).
- **Explore air quality anywhere in India:** load cached data.gov.in readings by state and city, or refresh them with your own API key.
- **Search transport:** bus stops, metro stations and airport terminals around any point, from the downloaded OpenStreetMap data.
- **Read school profiles by pincode:** who runs the schools and how staffing and resources vary, from UDISE+ 2024-25.
- **Install it on a phone:** the map is a progressive web app. Add it to your home screen from the browser; it opens offline with the data it has already loaded.

## Quick start

You need **Python 3.12 or newer** and **Node.js 22**.

```bash
git clone https://github.com/Sanjyot789/Localytics.git
cd Localytics
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
scripts/dev.sh
```

`scripts/dev.sh` starts the API on http://127.0.0.1:8766, installs the web dependencies the first time, and starts the map on **http://127.0.0.1:5173/**. Press Ctrl-C to stop both. Set `LOCALYTICS_PYTHON` to choose which Python it uses (for example a conda environment's).

To run the two parts separately:

```bash
python -m api                      # API on 127.0.0.1:8766 (--host, --port, --reload)
cd web && npm ci && npm run dev    # map on 127.0.0.1:5173, forwards /api to the API
```

To serve the built site from the API alone:

```bash
cd web && npm run build && cd ..
python -m api                      # the map is now at http://127.0.0.1:8766/
```

Interactive API docs are at http://127.0.0.1:8766/docs, and every endpoint is described in [docs/api.md](docs/api.md).

## Configuration

Copy `.env.example` to `.env` in the repository root and fill in what you need. None of these are needed to browse the map, the rankings, transport or schools.

| Variable | What it enables |
|---|---|
| `DATA_GOV_API_KEY` | Refreshing air-quality readings from [data.gov.in](https://www.data.gov.in/) (free key). |
| `GEMINI_API_KEY` or `GOOGLE_API_KEY` | The advisor chat, through Google Gemini. |
| `ANTHROPIC_API_KEY` | The advisor chat, through Anthropic Claude. |
| `ADVISOR_PROVIDER` | `gemini` or `anthropic`, when both keys are set. |
| `LOCALYTICS_ALLOWED_HOSTS` | Extra host names the API answers, such as your computer's LAN address to open the map from a phone with `python -m api --host 0.0.0.0`. By default it answers only `127.0.0.1` and `localhost`. |

Keep `.env` private; it is ignored by git. Government API requests can be slow or fail temporarily; a failed refresh leaves the cached readings in place with their timestamps.

## Factors and scoring

| Factor | Evidence used |
|---|---|
| Air quality | Nearby eligible PM2.5 monitor reading |
| Bus and metro | Mapped bus-stop and metro-station access |
| School proximity | Mapped schools; proximity only |
| Hospitals | Mapped hospital access |
| Public green spaces | Mapped parks, subject to access information |
| Gyms | Mapped gym access |
| Malls | Mapped shopping-mall access |
| EV charging | Mapped charging facilities |
| Airport terminals | Mapped terminal access within 25 km |
| Workplace distance | Straight-line distance to the destination you choose |

Importance ranges from **0 (ignore)** to **5 (very important)**. Positive priorities are normalised to sum to one:

```text
normalised_weight = factor_priority / sum_of_positive_priorities
area_score = 100 × sum(normalised_weight × factor_score)
```

Factor scores range from 0 to 1, higher meaning a better match:

- **Local services:** equal parts nearest-distance score and nearby-count score, within a 1, 2 or 5 km radius and a count cap of 5, 10 or 20, measured from the grid cell's centre.
- **Daily transit:** the mean of the bus-stop and metro-station scores.
- **Workplace:** `1 - min(distance_km / 50, 1)`.
- **PM2.5 indicator:** `1 - min(value / 250, 1)`. The cap is a project normalisation choice, not a health threshold or AQI conversion. A reading counts only from a monitor within 5 km; future readings are rejected. The map uses readings up to 60 days old, because live refreshes are occasional.

Cells with missing evidence for a weighted factor, or that fail a must-have requirement, are left out of the ranking rather than scored with redistributed weights. Clusters of similar areas are precomputed for discovery and never add to the score.

## Data, coverage and limitations

The repository ships with all map data built, so nothing needs downloading or processing to run it. Background map tiles and live API refreshes need internet access.

- **Homes, Gurugram:** buy and rent medians, ranges and listing counts from Magicbricks listings, collected by Flat Finder's pipeline; bedroom sizes read from brochures, HRERA plans and floor-plan OCR, each labelled with its source. Where a society has no listings, an estimate is shown marked "~".
- **Homes, Delhi:** OpenStreetMap buildings and residential areas, with **locality rent medians from August 2020** (OpenML dataset 43837). There are no Delhi sale prices, no per-building listings, and about 40% of the extra residential areas have no rent within 1 km. See [docs/delhi-open-data.md](docs/delhi-open-data.md).
- **Neighbourhood scores:** Delhi (1,487 cells) and Gurugram (1,257 cells). A cell can include non-residential land; it is a comparison unit, not a confirmed housing location.
- **Transport and amenities:** limited to the downloaded OpenStreetMap extracts. No mapped result does not prove no facility exists. Distances are straight lines, not routes or travel times.
- **Air quality:** PM2.5 colours are indicative bands, not an official AQI. Gurugram has readings only where a monitor sits within 5 km.
- **Schools:** see [School profiles](#school-profiles-by-pincode). Proximity counts toward the score; the pincode profiles never do.
- **Not scored:** water quality, crime, affordability, population density and commute times.

## Rebuilding the data

The Delhi and combined Delhi + Gurugram map data rebuild with one command. It downloads the OpenStreetMap extract and the rent listings into `data/raw/`, builds the data, and writes `web/public/data/manifest.json` with every input's source and checksum and every output's checksum:

```bash
python scripts/build_data.py                         # download, delhi, ncr
python scripts/build_data.py --pbf delhi.pbf --rents rents.arff   # use files you already have
python scripts/build_data.py gurgaon                 # how the Gurugram crawl works (does not crawl)
```

The neighbourhood evidence (`data/areas.sqlite`) is built separately from OpenStreetMap extracts:

```bash
python scripts/build_areas.py /path/to/delhi.pbf /path/to/other1.pbf
python scripts/evaluate_areas.py
```

Rebuilding replaces the database, including its cached air readings. Refresh air afterwards with `python scripts/refresh_air_cache.py Delhi` (data.gov.in) or `python scripts/refresh_air_openaq.py` (OpenAQ, needs `OPENAQ_API_KEY`), then rebuild the map data so PM2.5 colours match.

## School profiles by pincode

Delhi's 93 school pincodes each have a profile: the management mix (Dept. of Education, local body, aided, private unaided, central), highest level offered, board, main medium, and ranges (median with 10th–90th percentile) for pupil-teacher ratio, students per classroom, teachers with a postgraduate degree, teachers trained in computers and regular teachers, plus the share of schools with a smart board or a dedicated special educator, each beside the Delhi-wide value. Ranges are hidden for pincodes with fewer than 5 schools. A building's card shows the profile of the pincode it sits in, with the nearest named schools from OpenStreetMap.

There is deliberately no quality score. Pincode explains only a small share of the differences between schools, and basics such as water, library, electricity and internet are reported by nearly every school. The figures are school-reported staffing and resources, not learning outcomes. Pincodes are postal areas, not neighbourhoods or school catchments; a point within about 100 m of a boundary can land in the neighbouring pincode. Pincodes 110080 and 110090 (55 schools) have no boundary, so they appear in the pincode list but not on map lookups.

To rebuild, download `07_prof1.csv`, `07_fac.csv`, `07_tch.csv` and `07_enr1.csv` from the OpenCity UDISE+ page below into one folder, and the Delhi KML from the OpenCity pincode page:

```bash
python scripts/build_school_profiles.py /path/to/udise-folder
python scripts/build_pincode_boundaries.py /path/to/Delhi-Pincodes.kml
```

Both write to `data/schools/`. Restart the API afterwards.

## Development

```bash
python -m pip install -r requirements-dev.txt
ruff check .
python -m pytest -q                  # API, scoring, data and build tests (the advisor parity test needs Node)
python -m pytest -q pipeline/tests   # Flat Finder data pipeline
cd web && npx vitest run && npm run build
```

GitHub Actions runs all of these on every push and pull request to `main` (`.github/workflows/ci.yml`). API tests use synthetic responses and never call live services.

| Location | Purpose |
|---|---|
| `api/` | FastAPI service: map data, rankings, areas, air quality, transport, schools, advisor |
| `web/` | The map: Vite, plain JavaScript and MapLibre GL; a progressive web app |
| `web/public/data/` | Built map data and its `manifest.json` |
| `pipeline/` | Builders for the map data (Gurugram crawl and OCR, Delhi open data, NCR merge) |
| `areas.py`, `preferences.py`, `clustering.py` | Factor scoring, ranking, input validation and clustering |
| `air_client.py`, `observations.py`, `data_store.py` | Air-quality API, monitor observations and the SQLite evidence |
| `transport.py`, `school_profiles.py`, `osm_data.py` | Transport search, school profiles and OpenStreetMap processing |
| `data/` | Neighbourhood evidence (`areas.sqlite`), boundaries, school data, verified room sizes |
| `scripts/` | Data builds, air refreshes and `dev.sh` |
| `tests/` | Tests for everything above except the pipeline and the web app, which keep their tests beside their code |
| `docs/` | API reference and notes on the Delhi data and the original Flat Finder |

`project-documentation/` describes the earlier version of Localytics (a Flet app and a Flask site), kept for reference.

## Sources and licences

- **Map code:** the property map and its pipeline began as [Flat Finder](https://github.com/kairothq/flat-finder) by kairothq (MIT). See [NOTICE.md](NOTICE.md).
- **Gurugram listings:** medians and counts from Magicbricks listings.
- **Buildings, facilities and background maps:** [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. Extract fingerprints and bounds are recorded in `data/area_manifest.json`.
- **Delhi rents:** OpenML dataset 43837, "New-Delhi-Rental-Listings" (August 2020).
- **Delhi boundary:** [DataMeet Municipal Spatial Data](https://github.com/datameet/Municipal_Spatial_Data/tree/master/Delhi), [CC BY-SA 2.5 India](https://creativecommons.org/licenses/by-sa/2.5/in/). Notes in `data/boundary_source.md`. Not a certified legal boundary.
- **School profiles:** UDISE+ Delhi 2024-25, Ministry of Education, republished on [OpenCity](https://data.opencity.in/dataset/delhi-udise-2024-25) (public domain).
- **Pincode boundaries:** India Post boundaries republished by [OpenCity](https://data.opencity.in/dataset/pincode-maps-of-cities/resource/4fe127ea-5fbf-4d86-b456-605323a8caaf) (credited to India Post, compiled by Deepak Malghan). The page lists CC BY-SA and also public domain; keep the attribution and share any redistributed boundary file on the same terms.
- **Air observations:** [data.gov.in real-time air-quality dataset](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations) and [OpenAQ](https://openaq.org/).
- **Project code:** [MIT](LICENSE).

Localytics started as Group 7's Python analytics project.
