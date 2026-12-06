# Localytics API

One FastAPI service (`api/main.py`, app object `api.main:app`) serves everything the web map needs.

```sh
pip install -r requirements.txt
python -m api                          # 127.0.0.1:8766; options: --host, --port, --static DIR, --reload
uvicorn api.main:app --port 8766       # the same app, run by uvicorn directly
scripts/dev.sh                         # the API plus the Vite dev server for web/
```

Interactive schema: `GET /docs` (Swagger UI) and `GET /openapi.json` while the server runs. This page is the reference; the generated schema has no response models.

## Conventions

- **Base URL**: `http://127.0.0.1:8766`. All endpoints are under `/api/`.
- **Dev proxy**: `web/vite.config.js` forwards all of `/api` to the API (dev server and `vite preview`), so every endpoint below works from the Vite dev server.
- **POST bodies** must be sent as `Content-Type: application/json`; anything else is `415` (`{"detail": ...}` or, under `/api/localytics/`, `{"error": ...}`). This makes browsers send a CORS preflight for cross-site POSTs, which the API never approves, so other web pages cannot use your API keys.
- **Host names**: requests addressed to anything other than `127.0.0.1`, `localhost` or `[::1]` get `400 Invalid host header` (protection against DNS rebinding). Add names with `LOCALYTICS_ALLOWED_HOSTS` (comma-separated), for example your computer's LAN address when running `python -m api --host 0.0.0.0`.
- **JSON** responses have `Content-Type: application/json` and `Cache-Control: no-store`.
- **Errors**. Two shapes, by path family:
  - `/api/localytics/*` (the paths the map already used) keep their original error body: `{"error": "<message>"}`; the advisor endpoints add a code: `{"error": "<code>", "message": "<message>"}`.
  - Every other endpoint uses FastAPI's shape: `{"detail": "<message>"}`.
  - An unknown path under `/api/` returns `404 {"detail": "Not Found"}`. A POST to a GET-only endpoint returns `405 {"detail": "Method Not Allowed"}`; a GET to a POST-only endpoint returns `404 {"detail": "Not Found"}`.
- **Query values**: blank values (`?radius=`) are ignored as if absent; a repeated key uses its last value.
- **Numbers**: coordinates are WGS84 decimal degrees (`lat`, `lon`; the advisor uses `lng`). Distances are kilometres unless the field name ends in `_m` (metres). Timestamps are ISO 8601 strings; air-cache times are UTC (`+00:00`), station reading times are India time (`+05:30`).
- **Data**: everything is read from `data/areas.sqlite` (opened read-only except when `POST /api/air/refresh` writes the air cache), `connectivity/`, `data/schools/` and `web/public/data/ncr.json`. No endpoint calls the network except `POST /api/air/refresh` (data.gov.in) and `POST /api/localytics/advisor/chat` (Gemini or Anthropic).

### Preference parameters

Used by `/api/localytics/rank`, `/api/localytics/area`, `/api/areas/{cell_id}` and `/api/areas/export.csv`. All optional. These are the same parameters the old Flask area pages and CSV export took, so there was nothing to reconcile: one set, one validation (`preferences.py`).

| Parameter | Type | Default | Rule |
|---|---|---|---|
| `w_<factor>` | number 0–5 | `w_transit=4`, `w_school=3`, `w_hospital=3`, `w_park=3`, others `0` | Importance of a factor. Factors: `air`, `transit`, `school`, `hospital`, `park`, `gym`, `mall`, `ev`, `airport`, `workplace`. At least one must be > 0. |
| `radius` | integer | `2` | Local search radius in km: one of `1`, `2`, `5`. |
| `cap` | integer | `10` | Facility count that earns a full count score: one of `5`, `10`, `20`. |
| `work_lat`, `work_lon` | number | none | Workplace coordinates. Required (both) when `w_workplace` > 0. |
| `must_<category>` | number | none | Must-have: the nearest facility of this category within this many km (0.1 to `radius`). Categories: `metro_station`, `school`, `hospital`, `park`, `ev`. |

Invalid values give a 400 with one of these messages: `Importance must be between 0 and 5.`, `Choose at least one factor with positive importance.`, `Select one of the listed radii and count caps.`, `Select a workplace on the map or enter its coordinates.`, `Must-have distances must be from 0.1 km to the selected local radius.`, `Invalid latitude/longitude`, or Python's own message for an unparseable number (e.g. `could not convert string to float: 'x'`).

### Air snapshot

Area scores use one air-quality snapshot: every cached search for the states `delhi` and `haryana` (see `/api/air/searches`), grouped into monitors, dropping monitors whose reading is more than 48 hours older than the newest reading. A monitor counts for scoring when it is within 5 km and its reading is at most 1440 hours (60 days) old. The snapshot is re-read on every `/api/localytics/rank` and `/api/areas/export.csv` call and after a Delhi or Haryana `POST /api/air/refresh`.

---

## Health

### `GET /api/health`

```json
{"status": "ok", "cells": 2744, "data_built_at": "2026-10-24T05:22:23.682883+00:00", "air_fetched": "2026-11-24T19:49:01.498562+00:00"}
```

| Field | Type | Meaning |
|---|---|---|
| `status` | string | Always `"ok"` on 200. |
| `cells` | integer | Grid cells loaded (Delhi `DL43_*` and Gurugram `GG43_*`). |
| `data_built_at` | string | When `data/areas.sqlite` was built. |
| `air_fetched` | string or null | Newest fetch time in the air snapshot. |

Errors: `503 {"detail": "Area data is missing. ..."}` when `data/areas.sqlite` does not exist (every endpoint that needs the grid answers the same).

---

## Map endpoints (`/api/localytics`)

The paths the map used before the API existed (the other sections are used by the Explore panel and the neighbourhood CSV export). Their bodies are unchanged from the old stdlib service.

### `GET /api/localytics/grid`

The grid polygons, factor names and cluster groups. No parameters. Large (several MB); fetch once.

```json
{
  "factors": {"air": "Air quality (PM2.5)", "transit": "Bus and metro", "school": "School proximity", "hospital": "Hospitals", "park": "Public green spaces", "gym": "Gyms", "mall": "Malls", "ev": "EV charging", "airport": "Airport terminals", "workplace": "Workplace distance"},
  "grid": {"type": "FeatureCollection", "features": [
    {"id": 0, "type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[76.85, 28.563], "..."]]}, "properties": {"area": "DL43_680_3160"}}
  ]},
  "groups": {"DL43_680_3160": 1, "DL43_680_3161": 1}
}
```

- `factors`: object, factor key → display name (key order is the display order).
- `grid.features[].id`: integer index (0…n-1); `properties.area`: the cell id used everywhere else. `geometry` is a GeoJSON `Polygon` or `MultiPolygon`.
- `groups`: object, cell id → integer cluster label (a small integer; currently 1 or 2). Delhi cells only (Gurugram cells are absent); `{}` when the clustering report is stale.

### `GET /api/localytics/rank`

Every cell scored with the [preference parameters](#preference-parameters), best first.

```json
{
  "areas": [
    {"id": "DL43_717_3170", "label": "Sita Ram Bazaar vicinity (0.5 km)", "score": 97.17, "pm": 135.5},
    {"id": "GG43_663_3133", "label": "Dohki vicinity (9.2 km)", "score": null, "pm": null}
  ],
  "air_fetched": "2026-11-24T19:49:01.498562+00:00"
}
```

| Field | Type | Meaning |
|---|---|---|
| `areas` | array | One entry per cell (2744). Sorted: scored cells by `score` descending, then unscored cells; ties by `id`. |
| `areas[].id` | string | Cell id. |
| `areas[].label` | string | Nearest named locality and its distance. |
| `areas[].score` | number or null | 0–100, two decimals. `null` when a positively weighted factor has no evidence or a must-have fails or cannot be verified. |
| `areas[].pm` | number or null | PM2.5 (µg/m³) of the monitor used for scoring, or `null` if none qualifies. |
| `air_fetched` | string or null | Newest fetch time in the air snapshot. |

Errors: `400 {"error": "<preference message>"}`.

### `GET /api/localytics/area?id=<cell_id>`

One cell's full evaluation. Takes `id` plus the [preference parameters](#preference-parameters).

```json
{
  "id": "DL43_717_3170",
  "label": "Sita Ram Bazaar vicinity (0.5 km)",
  "lat": 28.643367215205323,
  "lon": 77.2251606786601,
  "scores": {"school": 0.95675, "hospital": 0.98375, "park": 0.9835, "gym": 0.31275, "mall": 0.127, "ev": 0.73275, "airport": 0.86396, "transit": 0.964875, "air": 0.458, "workplace": 0.8917},
  "score": 90.25,
  "missing": [],
  "checks": [{"factor": "park", "status": "pass", "limit": 1.0}],
  "contributions": {"air": 5.725, "transit": 24.121875, "school": 17.9390625, "hospital": 18.4453125, "park": 18.440625, "workplace": 5.5735},
  "air": {
    "name": "New Delhi", "lat": 28.63576, "lon": 77.22445, "distance_km": 0.85, "pm": 135.5, "age_hours": 254.6,
    "readings": [{"country": "India", "state": "Delhi", "city": "Delhi", "station": "New Delhi", "last_update": "25-11-2026 00:00:00", "latitude": "28.63576", "longitude": "77.22445", "pollutant_id": "PM2.5", "min_value": "87.0", "max_value": "185.0", "avg_value": "135.5"}],
    "score": 0.458, "scoring_monitor": "New Delhi", "scoring_value": 135.5, "scoring_distance_km": 0.85,
    "status": "PM2.5 indicator: lower values score better; not official AQI"
  },
  "features": {
    "school": {"count": 25, "nearest_km": 0.173, "coverage": true, "nearby": [
      {"name": "Anglo Arabic Public School", "km": 0.419, "lat": 28.6460991, "lon": 77.22220725, "method": "approximate_bbox_center", "osm": "way/265813745", "access": "unknown"}
    ]}
  },
  "work_km": 5.41
}
```

| Field | Type | Meaning |
|---|---|---|
| `id`, `label`, `lat`, `lon` | string, string, number, number | The cell and its centre. |
| `scores` | object | Every factor key → number 0–1 or `null` (no evidence). |
| `score` | number or null | As in `/rank`. |
| `missing` | string[] | Positively weighted factors with no evidence. |
| `checks` | array | One per `must_*` parameter: `factor` (category), `status` (`"pass"`, `"fail"` or `"unverified"`), `limit` (km). |
| `contributions` | object | Factor → points (0–100 scale) it adds; only positively weighted factors with evidence. Sums to `score` when the cell is scored. |
| `air` | object or null | `null` when no monitor is cached. `name/lat/lon/distance_km/pm/age_hours/readings` describe the **nearest** monitor (`pm` and `age_hours` may be null; `readings` are the raw data.gov.in rows, all values strings). `score/scoring_monitor/scoring_value/scoring_distance_km` describe the monitor **used for scoring** (all null if none qualifies). `status` explains which. |
| `features` | object | Keyed by category: `bus_stop`, `metro_station`, `airport_terminal`, `school`, `hospital`, `park`, `gym`, `mall`, `ev`, for the chosen `radius`. Each: `count` (integer, facilities within `radius`; within 25 km for `airport_terminal`), `nearest_km` (number or null), `coverage` (boolean, false = the map data does not cover the whole radius, so the factor is unknown), `nearby` (array, closest first: `name`, `km`, `lat`, `lon`, `method` (`"mapped_point"` or an approximation such as `"approximate_bbox_center"`), `osm` (`"node/123"` or `"way/123"`), `access`). |
| `work_km` | number or null | Straight-line km to the workplace, when one is given. |

Errors: `404 {"error": "Area unavailable."}` (unknown or missing `id`; checked first), `400 {"error": "<preference message>"}`.

### `GET /api/localytics/schools?lat=<lat>&lon=<lon>`

Schools around a point: the UDISE+ profile of its Delhi pincode and the nearest named schools from OpenStreetMap (Delhi and Gurugram).

```json
{
  "profile": {
    "status": "ok", "pincode": "110032", "schools": 127, "students": 69128, "teachers": 2608, "private_pct": 50,
    "management": [{"label": "Private unaided", "pct": 50, "count": 64}, {"label": "Local body", "pct": 24, "count": 31}],
    "stage": [{"label": "Up to primary", "pct": 52, "count": 66}],
    "medium": [{"label": "English", "pct": 54, "count": 68}, {"label": "Hindi", "pct": 46, "count": 59}],
    "indicators": [
      {"label": "Pupil-teacher ratio", "unit": "students per teacher", "here": {"median": "27.2", "range": "15.6–40.3"}, "delhi": "28.3"},
      {"label": "Students per classroom", "unit": "students", "here": {"median": "27.5", "range": "11.6–42.1"}, "delhi": "30.5"},
      {"label": "Teachers with a postgraduate degree", "unit": "% of teachers", "here": {"median": "47", "range": "14–78"}, "delhi": "43"}
    ],
    "delhi": {"schools": 5556, "private_pct": 47},
    "min_schools_for_range": 5
  },
  "nearby": [{"name": "Babu Ram Sr Sec School", "km": 0.68}, {"name": "Happy English School", "km": 0.97}],
  "source": "UDISE+ 2024-25 (Ministry of Education), republished by OpenCity"
}
```

- `profile.status`: `"ok"` (all fields above), `"outside"` (not in a Delhi pincode; no other fields), `"no_schools"` (adds only `pincode`), `"missing"` (profile files not built; no other fields).
- With `"ok"`: `private_pct` and each `pct` are integers (rounded); mixes are sorted by `count` descending; `indicators[].here` is `null` when the pincode has fewer than `min_schools_for_range` schools for it, otherwise `median` and `range` are preformatted strings (the range uses an en dash); `indicators[].delhi` is a string or null.
- `nearby`: up to 5 named schools within 2.5 km, closest first, one per name; `km` rounded to 0.01.

Errors: `400 {"error": "Send lat and lon."}` (missing or invalid coordinates).

### Advisor

The chat advisor turns a conversation into a **brief**, runs it over `web/public/data/ncr.json`, and returns ranked areas. The search needs no key; the chat needs `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) or `ANTHROPIC_API_KEY`.

POST bodies must be a JSON object of at most 20,000 bytes. Error bodies: `{"error": "<code>", "message": "<text>"}`, except the body errors `400 {"error": "Send a JSON object."}` and `413 {"error": "Request too large."}`.

| Code | Status | Meaning |
|---|---|---|
| `no_key` | 503 | No chat API key, or the key was rejected. Fall back to the form (`/advisor/search`). |
| `offline` | 503 | The model provider could not be reached. |
| `busy` | 503 | Rate limited or overloaded; try again. |
| `limit` | 400 | The conversation reached 30 messages; start a new session. |
| `refused` | 400 | The model declined; the conversation is unchanged. |
| `error` | 400 | Other chat problem (e.g. empty text). |
| `brief` | 400 | `/advisor/search`: the brief is incomplete; `message` says what is missing. |
| `error` | 500 | Unexpected server bug (`"Something went wrong in the advisor."`). |

#### `GET /api/localytics/advisor/status`

```json
{"llm": true, "provider": "gemini", "model": "gemini-3.5-flash-lite"}
```

`llm` boolean; `provider` `"gemini"`, `"anthropic"` or null; `model` string or null.

#### `POST /api/localytics/advisor/chat`

Body: `{"session": "<id>", "text": "<user message>"}`. `session` may be empty or new; the reply returns the id to reuse. `text` is cut to 1,500 characters. Sessions live in server memory (at most 50, oldest dropped) and vanish on restart.

```json
{"session": "a1b2…", "reply": "Here are the best areas …", "search": null}
```

`search` is null when the model asked a question instead of searching, otherwise the same object `/advisor/search` returns under `search`.

#### `POST /api/localytics/advisor/search`

Body: `{"brief": {…}}`.

| Brief field | Type | Required | Rule |
|---|---|---|---|
| `mode` | `"rent"` or `"buy"` | yes | `"buy"` with `city: "delhi"` is a `brief` error (Delhi has rents only). |
| `bhk` | integer[] (1–6) | yes | `5` also means `6`. |
| `city` | `"delhi"`, `"gurugram"` or `"both"` | yes | With `"both"`, each city is ranked separately. |
| `budget_max` | number > 0 | no | Rupees per month (rent) or total (buy). |
| `kinds` | string[] | no | Any of `"apartment"`, `"builder floor"`, `"villa"`, `"plot"`; default apartments and builder floors. |
| `must_be_near` | string[] | no | Hard filter, any of `"park"` (500 m), `"metro"` (1500 m, metro or rail), `"school"` (1000 m), `"hospital"` (2000 m), `"shopping"` (1500 m). |
| `nice_to_have` | string[] | no | Same keys; adds to the ranking only. |
| `air_priority` | `"none"`, `"some"` or `"high"` | no | Default `"some"`. |
| `workplace` | string | no | A locality or society name from the data (not free coordinates). Unknown names are a `brief` error. |
| `max_commute_km` | number | no | Straight-line limit to the workplace. |

```json
{"search": {
  "criteria": {"mode": "rent", "kinds": ["apartment", "builder floor"], "bhk": [3], "near": ["metro"], "city": null, "maxRent": 60000.0, "strictPrice": true,
               "commute": {"lat": 28.452815, "lng": 77.097745, "km": 10.0, "name": "Golf Course Road"}},
  "counts": {"matched": 82, "delhi": 0, "gurugram": 82, "without_locality": 0, "areas_ranked": 8},
  "areas": [{
    "rank": 1, "city": "Gurugram", "name": "Sector 92", "n": 3, "lat": 28.465593, "lng": 77.061218, "radius_m": 350,
    "price": {"median": 26250, "low": 11900.0, "high": 47100.0, "priced": 3, "listings": 6, "open_data": false},
    "pm25": {"median": 137.6, "low": 137.6, "high": 137.6, "known": 3, "of": 3},
    "nearest": {"park": 570, "metro": 1320, "school": 780, "hospital": 880, "shopping": 440},
    "commute_km": 3.8, "parts": {"cost": 0.56, "air": 0.45, "commute": 0.62}, "score": 56, "school": null,
    "buildings": [{"id": "s5000314", "name": "Green Parc II", "kind": "apartment", "price": 11900.0, "estimated": true, "pm25": 137.6, "score": 64, "lat": 28.465605, "lng": 77.061218}],
    "ids": ["s5336137", "s5000314", "s5017912"],
    "reasons": ["median rent ₹26k/month (range ₹12k to ₹47k, about 6 listings per building)", "56% under your budget"]
  }],
  "workplace": {"status": "found", "name": "Golf Course Road", "city": "Gurugram", "lat": 28.452815, "lng": 77.097745, "n": 24, "via": "locality"},
  "warnings": ["Commute is straight-line distance, not travel time."]
}}
```

- `criteria`: the filter-panel criteria (`web/src/filters.js` format) that reproduce this result on the map; `city` is `"Delhi"`, `"Gurugram"` or null (both); `maxRent`/`maxPrice`, `strictPrice` and `commute` appear only when set.
- `counts`: integers; `matched` buildings pass every hard filter.
- `areas`: up to 5 (with `"both"`: up to 2 per city), best first. `price` null when no building has a price; `pm25` is `{"known": 0, "of": n}` when no reading; `nearest` values are metres (or null); `commute_km` null without a workplace; `score` integer 0–100; `school` (Delhi only, else null) is `{"pincode", "schools", "private_pct", "pupil_teacher_ratio"}`; `ids` are building ids for highlighting on the map; `buildings` are the best few buildings.
- `workplace`: null without one.
- `warnings`: string[] of caveats to show.
- `why_empty` (only when `areas` is empty): `{"matches_if_dropped": {"<brief field>": <buildings that would match>}, "cheapest_available": <number or null>}`.

#### `POST /api/localytics/advisor/reset`

Body: `{"session": "<id>"}`. Forgets the conversation. Response: `{"ok": true}`.

---

## Areas

### `GET /api/areas/{cell_id}`

The same evaluation as `/api/localytics/area?id=…` (identical body), addressed by path. Takes the [preference parameters](#preference-parameters).

Errors (FastAPI shape; preferences are checked first): `400 {"detail": "<preference message>"}`, `404 {"detail": "Area unavailable."}`.

### `GET /api/areas/export.csv`

Every cell ranked with the [preference parameters](#preference-parameters), in the same order as `/api/localytics/rank`, as a CSV download (`Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename=localytics_areas.csv`).

Columns, in order: `area_id`, `nearby_locality`, `latitude`, `longitude`, `suitability_score` (empty when unscored), `missing_factors` (comma-separated factor keys), `air_score`, `transit_score`, `school_score`, `hospital_score`, `park_score`, `gym_score`, `mall_score`, `ev_score`, `airport_score`, `workplace_score` (0–1, empty when unknown), `pm25` (the scoring monitor's PM2.5, empty when none). A locality starting with `=`, `+`, `-` or `@` is prefixed with `'` so spreadsheets do not run it as a formula.

Compared with the old Flask export (`/areas/export.csv`): the same parameters and first 16 columns; `pm25` is new and last; rows now include Gurugram cells and use the air snapshot described above.

```
area_id,nearby_locality,latitude,longitude,suitability_score,missing_factors,air_score,transit_score,school_score,hospital_score,park_score,gym_score,mall_score,ev_score,airport_score,workplace_score,pm25
DL43_717_3170,Sita Ram Bazaar vicinity (0.5 km),28.643367215205323,77.2251606786601,97.17,,0.45799999999999996,0.964875,0.95675,0.98375,0.9835,0.31275,0.127,0.73275,0.8639600000000001,,135.5
```

Errors: `400 {"detail": "<preference message>"}`.

---

## Air quality

Readings come from the data.gov.in "Real time Air Quality Index" resource and are cached in `data/areas.sqlite` (table `air_cache`), one entry per search (state + optional city). Bands are indicative PM2.5 display bands, not official AQI.

### `GET /api/air/searches`

Every cached search, newest first.

```json
{"searches": [
  {"state": "haryana", "city": "gurugram", "fetched_at": "2026-11-24T19:49:01.491649+00:00", "records": 5},
  {"state": "delhi", "city": "", "fetched_at": "2026-11-10T11:59:30.697676+00:00", "records": 413}
]}
```

`state` and `city` are lower-case as stored; `city` is `""` for a whole-state search. `records` is the number of raw readings (integer). Use the pair with `/api/air/stations`.

### `GET /api/air/stations?state=<state>&city=<city>`

A cached search grouped into monitoring stations. `state` required, `city` optional (default whole state). Matching ignores case and extra spaces.

```json
{
  "state": "delhi", "city": "",
  "fetched_at": "2026-11-10T11:59:30.697676+00:00",
  "counts": {"records": 413, "stations": 59, "skipped": 0},
  "stations": [{
    "name": "DTU, Delhi - CPCB", "lat": 28.7500499, "lon": 77.1112615,
    "pm25": 311.0, "updated": "2026-11-10T16:00:00+05:30",
    "band": {"label": "Severe", "color": "#800000"},
    "readings": [{"pollutant_id": "NO2", "avg_value": "40", "min_value": "17", "max_value": "54", "last_update": "10-11-2026 16:00:00"}, "…"]
  }]
}
```

| Field | Type | Meaning |
|---|---|---|
| `state`, `city` | string | The cache key (lower-case). |
| `fetched_at` | string | When the search was fetched (UTC). |
| `counts.records` | integer | Raw readings in the search. |
| `counts.stations` | integer | Length of `stations`. |
| `counts.skipped` | integer | Readings dropped for missing or invalid coordinates. |
| `stations[].name` | string | Station name. |
| `stations[].lat`, `lon` | number | Station position. |
| `stations[].pm25` | number or null | Latest PM2.5 average (µg/m³); null if the station's latest PM2.5 reading is missing or `"NA"`, or it has none. |
| `stations[].updated` | string or null | Time of that PM2.5 reading (India time). |
| `stations[].band` | object | `label` and `color` (hex): `Good` ≤30 `#008000`, `Satisfactory` ≤60 `#8fbc3f`, `Moderate` ≤90 `#ffff00`, `Poor` ≤120 `#ff9900`, `Very poor` ≤250 `#ff0000`, `Severe` `#800000`, and `No PM2.5 data` `#808080` when `pm25` is null. |
| `stations[].readings` | array | Every pollutant reading at the station, as data.gov.in gave it: `pollutant_id` (e.g. `"PM2.5"`, `"PM10"`, `"NO2"`, `"CO"`), `avg_value`, `min_value`, `max_value` (strings, may be `"NA"`, or null when absent), `last_update` (string `"DD-MM-YYYY HH:MM:SS"`, India time, or null). |

Errors: `400 {"detail": "Enter a state, and keep each filter under 100 characters."}`; `404 {"detail": "No cached air-quality search for <state>[, <city>]. POST /api/air/refresh to fetch one."}`.

### `POST /api/air/refresh`

Fetches fresh readings from data.gov.in, caches them (replacing that state/city's previous entry) and returns them. Can take up to a couple of minutes for a whole state.

Body: `{"state": "Delhi", "city": ""}`. `state` required (1–100 characters after trimming), `city` optional (≤100). If an exact match returns nothing, the client retries with the state title-cased and then filters a whole-state result by city.

Response: the `/api/air/stations` object plus `cached`:

```json
{"state": "delhi", "city": "", "fetched_at": "2026-12-05T09:00:00.000000+00:00",
 "counts": {"records": 413, "stations": 59, "skipped": 0}, "stations": ["…"], "cached": true}
```

`cached` (boolean) is false if the database could not be written; the readings are still returned. A search with no readings returns 200 with zero counts, an empty `stations` and `cached: false`: it is not saved, so it never replaces an earlier cached search. A Delhi or Haryana refresh updates the air snapshot used for area scores.

Errors:
- `400 {"detail": "Send a JSON object."}` (body not a JSON object), `400 {"detail": "Enter a state, and keep each filter under 100 characters."}`, `413 {"detail": "Request too large."}`.
- `503 {"detail": "Air-quality refresh is not configured: set DATA_GOV_API_KEY in .env (a data.gov.in API key) and restart the API."}` when the key is unset, blank or the `.env.example` placeholder.
- `502 {"detail": "<message>"}` when data.gov.in fails; the cache is left unchanged. Messages include `"The API request failed (possibly a timeout or HTTP 502). Please try again."`, `"The API returned an unexpected response. Please try again."`, `"The query exceeded 200 pages. Please narrow it to a city."`.

---

## Transport

From the bundled OpenStreetMap extract in `connectivity/` (no network).

### `GET /api/transport/categories`

```json
{"categories": [
  {"id": "bus_stop", "label": "Bus stops", "color": "#2878b5"},
  {"id": "metro_station", "label": "Metro stations", "color": "#8b46a5"},
  {"id": "airport_terminal", "label": "Airport terminals", "color": "#db7618"}
]}
```

### `GET /api/transport/search?lat=&lon=&radius_km=&limit=`

Nearest stops and stations of each category around a point.

| Parameter | Type | Default | Rule |
|---|---|---|---|
| `lat`, `lon` | number | required | Valid coordinates. |
| `radius_km` | number | `5` | 0.1–100. |
| `limit` | integer | `5` | 1–20 results per category. |

```json
{
  "lat": 28.6139, "lon": 77.209, "radius_km": 5.0, "limit": 5, "covered": true,
  "results": {
    "bus_stop": [{"name": "Udyog Bhawan", "category": "bus_stop", "lat": 28.6126506, "lon": 77.211843, "distance_km": 0.31, "approximate": false, "coordinate_method": "mapped_point", "operator": null, "network": null, "osm_type": "node", "osm_id": "5483954474"}],
    "metro_station": ["…"],
    "airport_terminal": []
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `lat`, `lon`, `radius_km`, `limit` | number, number, number, integer | The parsed request. |
| `covered` | boolean | True when the whole search circle lies inside the extract's bounds; false means results may be incomplete (e.g. outside the Delhi region). |
| `results` | object | Always the three category keys; each an array, closest first, at most `limit`. |
| `…name` | string | `"Unnamed"` when OSM has no name. Several entries may be one physical station. |
| `…distance_km` | number | Straight-line, rounded to 0.001. |
| `…approximate` | boolean | True when the position is a computed centre (`coordinate_method` other than `"mapped_point"`), not an entrance. |
| `…coordinate_method` | string | e.g. `"mapped_point"`, `"approximate_bbox_center"`. |
| `…operator`, `…network` | string or null | From OSM tags. |
| `…osm_type`, `…osm_id` | string, string | `https://www.openstreetmap.org/<osm_type>/<osm_id>`. |

Errors: `400 {"detail": "Enter valid coordinates, a radius from 0.1 to 100 km, and 1–20 results per category."}`; `503 {"detail": "Local transport data is missing. Restore the connectivity folder from the download."}`.

---

## School profiles by pincode

Delhi UDISE+ 2024-25 school data per postal pincode (`data/schools/`). A profile describes schools; it is not a score. **Ranges rule**: an indicator's median and 10th–90th percentile range are shown only when at least `metadata.min_schools_for_range` (5) schools report it; otherwise `shown` is false and `median`, `p10`, `p90` are null.

Indicator stats object (used below): `{"n": integer (schools reporting), "shown": boolean, "median": number or null, "p10": number or null, "p90": number or null}`. Ratios have 1 decimal, percentages 0 decimals (still JSON numbers, e.g. `64.0`).

Mix entry (used below): `{"key": string, "label": string, "count": integer, "pct": number (1 decimal)}`, only categories with at least one school, in a fixed order.

### `GET /api/schools/pincodes`

```json
{
  "metadata": {
    "source": "UDISE+ Delhi 2024-25 school data …", "generated_at_utc": "2026-10-21T20:24:27.340523+00:00",
    "schools_total": 5556, "schools_without_pincode": 4, "pincode_count": 93, "min_schools_for_range": 5,
    "rules": ["…"], "not_shown": ["…"], "limitations": ["…"]
  },
  "delhi": {
    "schools": 5556, "students": 4491032, "teachers": 161958, "private_pct": 47.5,
    "management": [{"key": "dept_education", "label": "Dept. of Education", "count": 1071, "pct": 19.3}, "…"],
    "indicators": {
      "pupil_teacher_ratio": {"n": 5541, "shown": true, "median": 28.3, "p10": 16.5, "p90": 41.6},
      "students_per_classroom": {"…": "…"}, "pct_postgraduate_teachers": {"…": "…"}, "pct_computer_trained_teachers": {"…": "…"}
    }
  },
  "pincodes": [
    {"pincode": "110001", "has_boundary": true, "schools": 40, "students": 45245, "teachers": 1785, "private_pct": 27.5,
     "management": ["…mix entries…"], "indicators": {"pupil_teacher_ratio": {"n": 40, "shown": true, "median": 24.7, "p10": 15.0, "p90": 33.5}, "…": "…"}},
    {"pincode": "110004", "has_boundary": true, "schools": 1, "students": 1438, "teachers": 66, "private_pct": 0.0,
     "management": ["…"], "indicators": {"pupil_teacher_ratio": {"n": 1, "shown": false, "median": null, "p10": null, "p90": null}, "…": "…"}}
  ]
}
```

- `metadata`: the build's description; `rules`, `not_shown`, `limitations` are string[] to show as "how to read this".
- `delhi` and each `pincodes[]` entry: `schools`, `students`, `teachers` (integers), `private_pct` (number, 1 decimal: share run as private unaided), `management` (mix entries; keys `dept_education`, `local_body`, `aided`, `private_unaided`, `central`, `other`), `indicators` (object with exactly `pupil_teacher_ratio`, `students_per_classroom`, `pct_postgraduate_teachers`, `pct_computer_trained_teachers` → indicator stats).
- `pincodes[].pincode`: 6-digit string; `has_boundary`: false when the pincode has no polygon in the map file (a map click can never land on it). Ordered by pincode.

Errors: `503 {"detail": "School profile data is missing. Run python scripts/build_school_profiles.py /path/to/udise-folder."}`.

### `GET /api/schools/pincodes/{pincode}`

```json
{
  "pincode": "110001", "has_boundary": true,
  "schools": 40, "students": 45245, "teachers": 1785, "private_pct": 27.5,
  "management": [{"key": "local_body", "label": "Local body", "count": 15, "pct": 37.5}],
  "stage": [{"key": "primary", "label": "Up to primary", "count": 5, "pct": 12.5}, "…"],
  "board": [{"key": "cbse", "label": "CBSE", "count": 32, "pct": 80.0}],
  "medium": [{"key": "english", "label": "English", "count": 26, "pct": 65.0}],
  "indicators": [
    {"key": "pupil_teacher_ratio", "label": "Pupil-teacher ratio", "unit": "students per teacher",
     "here": {"n": 40, "shown": true, "median": 24.7, "p10": 15.0, "p90": 33.5},
     "delhi": {"n": 5541, "shown": true, "median": 28.3, "p10": 16.5, "p90": 41.6}}
  ],
  "shares": [
    {"key": "has_smart_board", "label": "Schools with a smart board or smart classroom",
     "here": {"n": 40, "yes": 37, "pct": 92.5}, "delhi": {"n": 5556, "yes": 3652, "pct": 65.7}}
  ],
  "delhi": {"schools": 5556, "students": 4491032, "teachers": 161958, "private_pct": 47.5},
  "metadata": {"…": "as in /api/schools/pincodes"}
}
```

- Mix keys: `management` as above; `stage`: `pre_primary`, `primary`, `upper_primary`, `secondary`, `higher_secondary`, `other`; `board`: `cbse`, `state_board`, `icse`, `other`, `no_secondary`; `medium`: `english`, `hindi`, `urdu`, `other`. Each mix's counts sum to `schools`.
- `indicators`: always these five, in this order: `pupil_teacher_ratio` (students per teacher), `students_per_classroom` (students), `pct_postgraduate_teachers`, `pct_computer_trained_teachers`, `pct_regular_teachers` (% of teachers). `here` and `delhi` are indicator stats objects.
- `shares`: `has_smart_board`, `has_special_educator`; `n` schools reporting, `yes` count, `pct` (1 decimal, null if `n` is 0).
- `delhi`: Delhi-wide totals for comparison.

Errors: `404 {"detail": "No school profile for pincode '<pincode>'."}` (not 6 digits, or no schools); `503` as above.

---

## The built web site

When `web/dist` exists (after `cd web && npm run build`), the API also serves it at `/` (`/` → `index.html`). `python -m api --static DIR` (repeatable) or `LOCALYTICS_STATIC=dir1:dir2` serves other folders instead. A file's pre-gzipped copy (`name.gz`) is sent when the browser accepts gzip; files under `assets/` get `Cache-Control: public, max-age=31536000, immutable`, others `no-cache`. Missing files are `404 {"detail": "Not Found"}`; there is no single-page-app fallback. API routes always take precedence.

## Configuration

Read from the environment and from `.env` in the repository root (python-dotenv, loaded at startup; real environment variables win).

| Variable | Used by |
|---|---|
| `DATA_GOV_API_KEY` | `POST /api/air/refresh` (free key from data.gov.in). |
| `GEMINI_API_KEY` or `GOOGLE_API_KEY` | Advisor chat via Google Gemini (preferred when set). |
| `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` | Advisor chat via Anthropic Claude. |
| `ADVISOR_PROVIDER` | `gemini` or `anthropic`, to choose when both keys are set. |
| `GEMINI_MODEL`, `ADVISOR_MODEL`, `GEMINI_BASE_URL` | Override the chat model or endpoint. |
| `LOCALYTICS_STATIC` | Folders to serve at `/` (default `web/dist`). |
| `LOCALYTICS_ALLOWED_HOSTS` | Extra host names the API answers (comma-separated), e.g. a LAN address. |
