"""Local bridge to the existing Localytics Python engine."""

import argparse
import json
import mimetypes
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

# explicit, because the system's mime database differs between machines and a module script with the wrong type fails silently
STATIC_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8",
                ".json": "application/json", ".geojson": "application/geo+json", ".csv": "text/csv; charset=utf-8",
                ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".wasm": "application/wasm"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("localytics", type=Path)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 inside a container")
    parser.add_argument("--static", type=Path, action="append", default=[], help="folder of the built site to serve (repeat for several roots; used on Cloud Run)")
    args = parser.parse_args()
    static_roots = [root.resolve() for root in args.static]
    sys.path.insert(0, str(args.localytics.resolve()))

    from areas import evaluate
    from config import FACTORS
    from geography import coordinates
    from native_app.service import LocalyticsService, Selection
    from preferences import preferences

    database = args.localytics / "data/areas.sqlite"
    service = LocalyticsService(database, include_gurugram=True)  # Delhi's cells and Gurugram's (added later); the Flask and Flet apps still see Delhi only

    # The map's neighbourhood air layer is a snapshot, like its building-level PM2.5: read every cached Delhi and Haryana (Gurugram) search,
    # ignore readings much older than the newest so both cities come from the same day, and show a reading's real age instead of refusing it
    # after 6 hours (the live Flask and Flet apps keep that rule: this setting is only in this process).
    import areas
    from observations import freshest_only, monitors

    areas.MONITOR_MAX_AGE_HOURS = 24 * 60

    def load_snapshot():
        rows, fetched = [], []
        with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
            for query, stamp, payload in db.execute("SELECT query, fetched_at, payload FROM air_cache ORDER BY fetched_at"):
                if json.loads(query)[0] in ("delhi", "haryana"):
                    rows += json.loads(payload)
                    fetched.append(stamp)
        service.air_rows, service.air_fetched = rows, (max(fetched) if fetched else None)
        service.stations = freshest_only(monitors(rows))

    service.reload_air = load_snapshot
    service.reload_air()
    service.apply(service.selection)

    import advisor
    import schools
    from advisor_chat import Advisor, ChatError

    chat = Advisor(args.localytics)

    def preferences_arguments(values):
        weights, radius, cap, workplace, must = preferences(values)
        return weights, radius, cap, service.stations, workplace, must

    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, body):
            payload = json.dumps(body, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def static(self, path, head=False):
            """Serve the built site (only when --static is given): pre-gzipped copies are used when the browser accepts them."""
            relative = unquote(path).lstrip("/") or "index.html"
            found = None
            for root in static_roots:
                candidate = (root / relative).resolve()
                if candidate.is_file() and candidate.is_relative_to(root):  # each root is checked on its own: no path can climb out of it
                    found = candidate
                    break
            if found is None:
                return self.respond(404, {"error": "Not found."})
            kind = STATIC_TYPES.get(found.suffix.lower()) or mimetypes.guess_type(found.name)[0] or "application/octet-stream"
            gzipped = found.with_name(found.name + ".gz")
            use_gzip = gzipped.is_file() and "gzip" in (self.headers.get("Accept-Encoding") or "")
            payload = (gzipped if use_gzip else found).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Cache-Control", "public, max-age=31536000, immutable" if relative.startswith("assets/") else "no-cache")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if not head:
                self.wfile.write(payload)

        def do_HEAD(self):
            url = urlsplit(self.path)
            if static_roots and not url.path.startswith("/api/"):
                return self.static(url.path, head=True)
            self.respond(404, {"error": "Unknown endpoint."})

        def do_POST(self):
            """Chat advisor: /advisor/chat (needs an API key), /advisor/search (the same engine, no key), /advisor/reset."""
            url = urlsplit(self.path)
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > 20000:
                    return self.respond(413, {"error": "Request too large."})
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("expected a JSON object")
            except ValueError:
                return self.respond(400, {"error": "Send a JSON object."})
            try:
                if url.path == "/api/localytics/advisor/chat":
                    return self.respond(200, chat.chat(str(body.get("session") or ""), str(body.get("text") or "")))
                if url.path == "/api/localytics/advisor/search":
                    return self.respond(200, dict(search=advisor.search(body.get("brief") or {})))
                if url.path == "/api/localytics/advisor/reset":
                    chat.reset(str(body.get("session") or ""))
                    return self.respond(200, {"ok": True})
            except ChatError as exc:
                return self.respond(503 if exc.code in ("no_key", "offline", "busy") else 400, {"error": exc.code, "message": exc.message})
            except advisor.BriefError as exc:
                return self.respond(400, {"error": "brief", "message": str(exc)})
            except Exception as exc:  # never leave the page hanging on a bug
                print("advisor error:", repr(exc), file=sys.stderr)
                return self.respond(500, {"error": "error", "message": "Something went wrong in the advisor."})
            self.respond(404, {"error": "Unknown endpoint."})

        def do_GET(self):
            url = urlsplit(self.path)
            status = 200
            if url.path == "/api/localytics/advisor/status":
                body = chat.status()
            elif url.path == "/api/localytics/grid":
                body = {
                    "factors": FACTORS,
                    "grid": {
                        "type": "FeatureCollection",
                        "features": [
                            {"id": i, "type": "Feature", "geometry": cell["geometry"],
                             "properties": {"area": cell["id"]}}
                            for i, cell in enumerate(service.cells)
                        ],
                    },
                    "groups": service.clusters().get("labels", {}),
                }
            elif url.path == "/api/localytics/rank":
                try:
                    service.reload_air()
                    service.apply(Selection(*preferences(dict(parse_qsl(url.query)))))
                    body = {"areas": [
                        {"id": row["id"], "label": row["label"], "score": row["score"],
                         "pm": row["air"]["scoring_value"] if row["air"] else None}
                        for row in service.results
                    ],
                            "air_fetched": service.air_fetched}
                except ValueError as exc:
                    status, body = 400, {"error": str(exc)}
            elif url.path == "/api/localytics/area":
                values = dict(parse_qsl(url.query))
                cell = service.cells_by_id.get(values.get("id"))
                if cell is None:
                    status, body = 404, {"error": "Area unavailable."}
                else:
                    try:
                        body = evaluate(cell, *preferences_arguments(values))
                    except ValueError as exc:
                        status, body = 400, {"error": str(exc)}
            elif url.path == "/api/localytics/schools":
                try:
                    values = dict(parse_qsl(url.query))
                    lat, lon = coordinates(values["lat"], values["lon"])
                    body = schools.lookup(database, lat, lon)  # the pincode's UDISE+ profile (Delhi only) and the nearest named schools
                except (KeyError, ValueError):
                    status, body = 400, {"error": "Send lat and lon."}
            elif static_roots and not url.path.startswith("/api/"):
                return self.static(url.path)
            else:
                status, body = 404, {"error": "Unknown endpoint."}
            payload = json.dumps(body, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()  # a slow chat reply must not block the map's data


if __name__ == "__main__":
    main()
