"""The Localytics API. Run locally with `python -m api` or `uvicorn api.main:app --port 8766`.

Paths under /api/localytics/ are the ones the web map (web/src) already calls; their JSON, including
errors as {"error": ...}, is unchanged from the old stdlib service. Every other endpoint reports
errors FastAPI's way, as {"detail": "..."}. docs/api.md describes every endpoint.
"""

import csv
import io
import json
import math
import mimetypes
import os
import sys
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

import air_client
import data_store
import school_profiles as sp
from api import ROOT, school_pages, schools
from api import advisor as advisor_engine
from api.advisor_chat import Advisor, ChatError
from api.air import api_key_configured, stations_payload, validate
from api.engine import SNAPSHOT_REGIONS, Engine
from config import FACTORS, TRANSPORT_CATEGORIES
from geography import coordinates, covered_radius
from preferences import preferences
from transport import search_transport
from transport_data import source_bounds

MAX_BODY_BYTES = 20000
# Only answer requests addressed to this machine by name, so a web page cannot reach the API
# through DNS rebinding. Add names (comma-separated) with LOCALYTICS_ALLOWED_HOSTS, for example
# the computer's LAN address when running with --host 0.0.0.0.
LOCAL_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
DEFAULT_STATIC = ROOT / "web" / "dist"
# explicit, because the system's mime database differs between machines and a module script with
# the wrong type fails silently
STATIC_TYPES = {
    ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
    ".html": "text/html; charset=utf-8", ".json": "application/json",
    ".geojson": "application/geo+json", ".csv": "text/csv; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2",
    ".wasm": "application/wasm",
}
AREA_DATA_MISSING = "Area data is missing. Restore data/areas.sqlite or run scripts/build_areas.py."
SCHOOL_DATA_MISSING = (
    "School profile data is missing. Run python scripts/build_school_profiles.py "
    "/path/to/udise-folder."
)
TRANSPORT_INVALID = (
    "Enter valid coordinates, a radius from 0.1 to 100 km, and 1–20 results per category."
)
TRANSPORT_MISSING = (
    "Local transport data is missing. Restore the connectivity folder from the download."
)


class CompatJSONResponse(JSONResponse):
    """JSON exactly as the old stdlib service wrote it (json.dumps with default=str)."""

    def render(self, content):
        return json.dumps(content, default=str).encode()


def legacy(body, status=200):
    return CompatJSONResponse(body, status_code=status)


# ---------- shared state ----------
_engines, _engines_lock = {}, threading.Lock()
_advisor, _advisor_lock = None, threading.Lock()


def get_engine():
    """The Engine for data_store.DB (tests point DB at a scratch copy)."""
    path = Path(data_store.DB)
    key = str(path.resolve())
    with _engines_lock:
        if key not in _engines:
            if not path.exists():
                raise HTTPException(503, AREA_DATA_MISSING)
            _engines[key] = Engine(path)
        return _engines[key]


def loaded_engine():
    """The Engine if it has been loaded already, else None (never loads the grid)."""
    with _engines_lock:
        return _engines.get(str(Path(data_store.DB).resolve()))


def get_advisor():
    global _advisor
    with _advisor_lock:
        if _advisor is None:
            _advisor = Advisor(ROOT)
        return _advisor


def query_values(request):
    """Query parameters as the old service read them: blank values dropped, last value wins."""
    return {k: v for k, v in request.query_params.multi_items() if v != ""}


def read_preferences(values):
    try:
        return preferences(values)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(400, str(exc)) from None


async def json_object(request):
    """The request body as a dict, or a (status, message) pair describing why not."""
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_BODY_BYTES:
        return None, (413, "Request too large.")
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        # A JSON content type makes browsers ask permission (CORS preflight) before a cross-site
        # POST, and this API grants none, so other web pages cannot spend the user's API keys.
        return None, (415, "Send the body as application/json.")
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        return None, (413, "Request too large.")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return None, (400, "Send a JSON object.")
    if not isinstance(body, dict):
        return None, (400, "Send a JSON object.")
    return body, None


# ---------- the app ----------
def create_app(static_roots=None):
    """static_roots: folders of the built web site to serve at /. Defaults to LOCALYTICS_STATIC
    (os.pathsep-separated) or else web/dist; a folder that does not exist is skipped."""
    load_dotenv(ROOT / ".env")
    if static_roots is None:
        configured = os.environ.get("LOCALYTICS_STATIC", "")
        static_roots = [Path(p) for p in configured.split(os.pathsep) if p] or [DEFAULT_STATIC]
    static_roots = [Path(root).resolve() for root in static_roots]

    @asynccontextmanager
    async def lifespan(app):
        try:
            await run_in_threadpool(get_engine)  # load the grid before the first request
        except HTTPException as exc:
            print("Localytics API:", exc.detail, file=sys.stderr)
        yield

    app = FastAPI(
        title="Localytics API",
        version="2.0.0",
        description="Neighbourhood scoring, air quality, transport and school data for the map.",
        lifespan=lifespan,
    )
    extra_hosts = os.environ.get("LOCALYTICS_ALLOWED_HOSTS", "")
    allowed_hosts = LOCAL_HOSTS + [h.strip() for h in extra_hosts.split(",") if h.strip()]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)

    @app.middleware("http")
    async def no_store(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    register_legacy(app)
    register_api(app)
    register_static(app, static_roots)
    return app


def register_legacy(app):
    """/api/localytics/*: the paths and JSON the web map already uses."""

    @app.get("/api/localytics/grid")
    def grid():
        engine = get_engine()
        body = getattr(engine, "grid_body", None)
        if body is None:
            body = engine.grid_body = {
                "factors": FACTORS,
                "grid": {
                    "type": "FeatureCollection",
                    "features": [
                        {"id": i, "type": "Feature", "geometry": cell["geometry"],
                         "properties": {"area": cell["id"]}}
                        for i, cell in enumerate(engine.cells)
                    ],
                },
                "groups": engine.clusters().get("labels", {}),
            }
        return legacy(body)

    @app.get("/api/localytics/rank")
    def rank(request: Request):
        engine = get_engine()
        try:
            weights, radius, cap, workplace, must = preferences(query_values(request))
            engine.reload_air()
            results = engine.rank(weights, radius, cap, workplace, must)
        except (ValueError, OverflowError) as exc:
            return legacy({"error": str(exc)}, 400)
        return legacy({
            "areas": [
                {"id": row["id"], "label": row["label"], "score": row["score"],
                 "pm": row["air"]["scoring_value"] if row["air"] else None}
                for row in results
            ],
            "air_fetched": engine.air_fetched,
        })

    @app.get("/api/localytics/area")
    def area(request: Request):
        engine = get_engine()
        values = query_values(request)
        cell = engine.cells_by_id.get(values.get("id"))
        if cell is None:
            return legacy({"error": "Area unavailable."}, 404)
        try:
            return legacy(engine.evaluate(cell, *preferences(values)))
        except (ValueError, OverflowError) as exc:
            return legacy({"error": str(exc)}, 400)

    @app.get("/api/localytics/schools")
    def school_lookup(request: Request):
        values = query_values(request)
        try:
            lat, lon = coordinates(values["lat"], values["lon"])
        except (KeyError, ValueError):
            return legacy({"error": "Send lat and lon."}, 400)
        # the pincode's UDISE+ profile (Delhi only) and the nearest named schools
        return legacy(schools.lookup(data_store.DB, lat, lon))

    @app.get("/api/localytics/advisor/status")
    def advisor_status():
        return legacy(get_advisor().status())

    async def advisor_call(request, action):
        body, problem = await json_object(request)
        if problem:
            return legacy({"error": problem[1]}, problem[0])
        try:
            return legacy(await run_in_threadpool(action, body))
        except ChatError as exc:
            status = 503 if exc.code in ("no_key", "offline", "busy") else 400
            return legacy({"error": exc.code, "message": exc.message}, status)
        except advisor_engine.BriefError as exc:
            return legacy({"error": "brief", "message": str(exc)}, 400)
        except Exception as exc:  # never leave the page hanging on a bug
            print("advisor error:", repr(exc), file=sys.stderr)
            return legacy(
                {"error": "error", "message": "Something went wrong in the advisor."}, 500
            )

    @app.post("/api/localytics/advisor/chat")
    async def advisor_chat(request: Request):
        def action(body):
            return get_advisor().chat(str(body.get("session") or ""), str(body.get("text") or ""))

        return await advisor_call(request, action)

    @app.post("/api/localytics/advisor/search")
    async def advisor_search(request: Request):
        return await advisor_call(
            request, lambda body: dict(search=advisor_engine.search(body.get("brief") or {}))
        )

    @app.post("/api/localytics/advisor/reset")
    async def advisor_reset(request: Request):
        def action(body):
            get_advisor().reset(str(body.get("session") or ""))
            return {"ok": True}

        return await advisor_call(request, action)


def register_api(app):
    """Endpoints that until now only existed in the Flask site or the Flet app."""

    @app.get("/api/health")
    def health():
        engine = get_engine()
        return dict(
            status="ok",
            cells=len(engine.cells),
            data_built_at=engine.manifest.get("built_at"),
            air_fetched=engine.air_fetched,
        )

    # ----- air quality -----
    @app.get("/api/air/searches")
    def air_searches():
        return dict(
            searches=[
                dict(state=state, city=city, fetched_at=fetched, records=count)
                for state, city, fetched, count in data_store.air_searches()
            ]
        )

    @app.get("/api/air/stations")
    def air_stations(state: str = "", city: str = ""):
        try:
            state, city = validate(state, city)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        records, fetched = data_store.query_air(state, city)
        if fetched is None:
            where = f"{state}, {city}" if city else state
            raise HTTPException(
                404,
                f"No cached air-quality search for {where}. POST /api/air/refresh to fetch one.",
            )
        return stations_payload(state.casefold(), city.casefold(), fetched, records)

    @app.post("/api/air/refresh")
    async def air_refresh(request: Request):
        body, problem = await json_object(request)
        if problem:
            raise HTTPException(problem[0], problem[1])
        try:
            state, city = validate(body.get("state"), body.get("city"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        if not api_key_configured():
            raise HTTPException(
                503,
                "Air-quality refresh is not configured: set DATA_GOV_API_KEY in .env "
                "(a data.gov.in API key) and restart the API.",
            )
        try:
            records = await run_in_threadpool(air_client.fetch_records, state, city)
        except air_client.FetchError as exc:
            raise HTTPException(502, str(exc)) from None
        # An empty answer (often a misspelt city) is not saved: it would replace a good cached
        # search with nothing and list an empty search in the explorer.
        cached = bool(records) and await run_in_threadpool(data_store.cache_air, state, city, records)
        fetched = data_store.query_air(state, city)[1] if cached else None
        engine = loaded_engine()
        if cached and engine is not None and state.casefold() in SNAPSHOT_REGIONS:
            await run_in_threadpool(engine.reload_air)
        payload = stations_payload(
            state.casefold(),
            city.casefold(),
            fetched or datetime.now(timezone.utc).isoformat(),
            records,
        )
        return dict(payload, cached=cached)

    # ----- transport -----
    @app.get("/api/transport/categories")
    def transport_categories():
        return dict(
            categories=[
                dict(id=key, label=label, color=color)
                for key, (label, color) in TRANSPORT_CATEGORIES.items()
            ]
        )

    @app.get("/api/transport/search")
    def transport_search(lat: str = "", lon: str = "", radius_km: str = "5", limit: str = "5"):
        try:
            lat_value, lon_value = coordinates(lat, lon)
            radius, count = float(radius_km), int(limit)
            if not (math.isfinite(radius) and 0.1 <= radius <= 100 and 1 <= count <= 20):
                raise ValueError
        except (ValueError, OverflowError):
            raise HTTPException(400, TRANSPORT_INVALID) from None
        try:
            found = search_transport(lat_value, lon_value, radius, count)
        except OSError:
            raise HTTPException(503, TRANSPORT_MISSING) from None
        return dict(
            lat=lat_value,
            lon=lon_value,
            radius_km=radius,
            limit=count,
            covered=covered_radius(lat_value, lon_value, radius, source_bounds()),
            results={
                category: [transport_place(p) for p in places]
                for category, places in found.items()
            },
        )

    # ----- areas (grid cells) -----
    @app.get("/api/areas/export.csv")
    def areas_export(request: Request):
        weights, radius, cap, workplace, must = read_preferences(query_values(request))
        engine = get_engine()
        engine.reload_air()
        results = engine.rank(weights, radius, cap, workplace, must)
        return Response(
            export_csv(results),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=localytics_areas.csv"},
        )

    @app.get("/api/areas/{cell_id}")
    def area_detail(cell_id: str, request: Request):
        weights, radius, cap, workplace, must = read_preferences(query_values(request))
        engine = get_engine()
        cell = engine.cells_by_id.get(cell_id)
        if cell is None:
            raise HTTPException(404, "Area unavailable.")
        return legacy(engine.evaluate(cell, weights, radius, cap, workplace, must))

    # ----- school profiles by pincode -----
    @app.get("/api/schools/pincodes")
    def school_pincodes():
        data = sp.load_profiles()
        if data is None:
            raise HTTPException(503, SCHOOL_DATA_MISSING)
        return school_pages.pincode_list(data)

    @app.get("/api/schools/pincodes/{pincode}")
    def school_pincode(pincode: str):
        data = sp.load_profiles()
        if data is None:
            raise HTTPException(503, SCHOOL_DATA_MISSING)
        profile = sp.find_pincode(data, pincode) if sp.valid_pincode(pincode) else None
        if profile is None:
            raise HTTPException(404, f"No school profile for pincode {pincode!r}.")
        return school_pages.pincode_detail(data, profile)


def transport_place(p):
    return dict(
        name=p.get("name") or "Unnamed",
        category=p["category"],
        lat=p["latitude"],
        lon=p["longitude"],
        distance_km=round(p["distance_km"], 3),
        approximate=p.get("coordinate_method") != "mapped_point",
        coordinate_method=p.get("coordinate_method") or "unknown",
        operator=p.get("operator") or None,
        network=p.get("network") or None,
        osm_type=p.get("osm_type"),
        osm_id=p.get("osm_id"),
    )


def export_csv(results):
    stream = io.StringIO()
    writer = csv.writer(stream)
    keys = list(FACTORS)
    writer.writerow(
        ["area_id", "nearby_locality", "latitude", "longitude", "suitability_score",
         "missing_factors"]
        + [k + "_score" for k in keys]
        + ["pm25"]
    )
    for r in results:
        label = r["label"]
        # Prevent spreadsheet formulas in user-sourced place labels.
        label = "'" + label if label.startswith(("=", "+", "-", "@", "\t", "\r")) else label
        pm = r["air"]["scoring_value"] if r["air"] else None
        writer.writerow(
            [r["id"], label, r["lat"], r["lon"], r["score"], ",".join(r["missing"])]
            + [r["scores"][k] for k in keys]
            + [pm]
        )
    return stream.getvalue().encode("utf-8")


def register_static(app, roots):
    """The built web site (web/dist) at /, as the old service's --static did: pre-gzipped copies
    are sent when the browser accepts gzip, hashed files under assets/ are cached for a year."""

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def static(path: str, request: Request):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        relative = path.lstrip("/") or "index.html"
        found = None
        for root in roots:
            try:
                candidate = (root / relative).resolve()
            except (ValueError, OSError):  # e.g. a NUL byte in the path
                raise HTTPException(404, "Not Found") from None
            # each root is checked on its own: no path can climb out of it
            if candidate.is_file() and candidate.is_relative_to(root):
                found = candidate
                break
        if found is None:
            raise HTTPException(404, "Not Found")
        kind = (
            STATIC_TYPES.get(found.suffix.lower())
            or mimetypes.guess_type(found.name)[0]
            or "application/octet-stream"
        )
        gzipped = found.with_name(found.name + ".gz")
        use_gzip = gzipped.is_file() and "gzip" in (request.headers.get("accept-encoding") or "")
        payload = (gzipped if use_gzip else found).read_bytes()
        headers = {
            "Vary": "Accept-Encoding",
            "Cache-Control": "public, max-age=31536000, immutable"
            if relative.startswith("assets/")
            else "no-cache",
        }
        if use_gzip:
            headers["Content-Encoding"] = "gzip"
        if request.method == "HEAD":
            headers["Content-Length"] = str(len(payload))
            return Response(status_code=200, media_type=kind, headers=headers)
        return Response(payload, media_type=kind, headers=headers)


app = create_app()
