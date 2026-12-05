"""Local evidence storage (data/areas.sqlite) shared by the API and the build scripts."""

import json
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from config import DATA_DIR

DB = DATA_DIR / "areas.sqlite"


class AreaRepository:
    """A repository owns its path: clients never share mutable global file settings."""

    def __init__(self, database):
        self.database = Path(database)
        self._datasets = {}

    def _read_only(self):
        return sqlite3.connect(self.database.resolve().as_uri() + "?mode=ro", uri=True)

    def dataset(self, include_gurugram=False):
        """(cells, manifest). Delhi's cells only unless Gurugram's (GG43_* rows, added later) are asked for: the web site, the
        clustering and the evaluation reports were all made on Delhi alone and keep seeing exactly that."""
        include = bool(include_gurugram)
        if include not in self._datasets:
            query = "SELECT payload FROM cells" + ("" if include else " WHERE substr(id, 1, 5) <> 'GG43_'") + " ORDER BY id"
            with self._read_only() as db:
                manifest = json.loads(
                    db.execute("SELECT value FROM metadata WHERE key=?", ("manifest",)).fetchone()[
                        0
                    ]
                )
                cells = [json.loads(r[0]) for r in db.execute(query)]
            self._datasets[include] = cells, manifest
        return self._datasets[include]

    def cache_air(self, state, city, records):
        if not self.database.exists():
            return False
        query = json.dumps([state.casefold(), city.casefold()])
        try:
            with sqlite3.connect(self.database, timeout=15) as db:
                db.execute(
                    "INSERT OR REPLACE INTO air_cache VALUES (?,?,?)",
                    (query, datetime.now(timezone.utc).isoformat(), json.dumps(records)),
                )
            return True
        except (sqlite3.Error, OSError):
            return False

    def query_air(self, state, city):
        if not self.database.exists():
            return [], None
        query = json.dumps([state.casefold(), city.casefold()])
        with self._read_only() as db:
            row = db.execute(
                "SELECT payload,fetched_at FROM air_cache WHERE query=?", (query,)
            ).fetchone()
        return (json.loads(row[0]), row[1]) if row else ([], None)

    def air_records(self, state="Delhi"):
        if not self.database.exists():
            return [], None
        with sqlite3.connect(self.database) as db:
            rows = db.execute(
                "SELECT query,fetched_at,payload FROM air_cache ORDER BY fetched_at DESC"
            ).fetchall()
        for query, stamp, payload in rows:
            region, city = json.loads(query)
            if region == state.casefold() and not city:
                return json.loads(payload), stamp
        records = []
        seen = set()
        latest = None
        for query, stamp, payload in rows:
            if json.loads(query)[0] != state.casefold():
                continue
            latest = latest or stamp
            for row in json.loads(payload):
                key = (row.get("station"), row.get("pollutant_id"), row.get("last_update"))
                if key not in seen:
                    records.append(row)
                    seen.add(key)
        return records, latest

    def air_searches(self):
        """Every cached air-quality search, newest first: [(state, city, fetched_at, record_count)].
        state and city are stored casefolded; city is "" for a whole-state search."""
        if not self.database.exists():
            return []
        with self._read_only() as db:
            rows = db.execute(
                "SELECT query, fetched_at, json_array_length(payload) FROM air_cache"
                " ORDER BY fetched_at DESC"
            ).fetchall()
        return [(*json.loads(query), stamp, count) for query, stamp, count in rows]

    def air_snapshot(self, regions):
        """All cached readings whose state is in regions (casefolded), oldest search first, and the
        newest fetch time among them: (rows, fetched_at or None)."""
        if not self.database.exists():
            return [], None
        rows, fetched = [], []
        with self._read_only() as db:
            for query, stamp, payload in db.execute(
                "SELECT query, fetched_at, payload FROM air_cache ORDER BY fetched_at"
            ):
                if json.loads(query)[0] in regions:
                    rows += json.loads(payload)
                    fetched.append(stamp)
        return rows, (max(fetched) if fetched else None)

    def read_report(self, name):
        if Path(name).name != name:
            raise ValueError("Report name must be a filename.")
        try:
            return json.loads(self.database.with_name(name).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            return None


@lru_cache(maxsize=4)
def _repository(path):
    return AreaRepository(path)


def dataset():
    return _repository(DB).dataset()


def cache_air(state, city, records):
    return _repository(DB).cache_air(state, city, records)


def air_records():
    return _repository(DB).air_records()


def read_report(name):
    return _repository(DB).read_report(name)


def query_air(state, city):
    return _repository(DB).query_air(state, city)


def air_searches():
    return _repository(DB).air_searches()
