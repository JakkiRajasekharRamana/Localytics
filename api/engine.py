"""The area engine behind the API: grid cells, the cached air snapshot and preference-based ranking.

One Engine per database file. It is read-only apart from swapping in a freshly read air snapshot, so
concurrent requests can share it.
"""

import threading

import areas
from data_store import AreaRepository
from observations import freshest_only, monitors

# The map's neighbourhood air layer is a snapshot, like its building-level PM2.5: every cached Delhi
# and Haryana (Gurugram) search is read, readings much older than the newest are dropped
# (observations.freshest_only) so both cities come from the same day, and a reading's real age is
# shown instead of refusing it after config.MONITOR_MAX_AGE_HOURS (6 h).
SNAPSHOT_REGIONS = ("delhi", "haryana")
SNAPSHOT_MAX_AGE_HOURS = 24 * 60


class Engine:
    def __init__(self, database):
        self.repository = AreaRepository(database)
        self.database = self.repository.database
        # Delhi's cells and Gurugram's (GG43_* ids, added later).
        self.cells, self.manifest = self.repository.dataset(include_gurugram=True)
        self.cells_by_id = {c["id"]: c for c in self.cells}
        self._lock = threading.Lock()
        self.stations, self.air_fetched = [], None
        self.reload_air()

    def reload_air(self):
        rows, fetched = self.repository.air_snapshot(SNAPSHOT_REGIONS)
        stations = freshest_only(monitors(rows))
        with self._lock:
            self.stations, self.air_fetched = stations, fetched

    def rank(self, weights, radius, cap, workplace, must):
        return areas.rank(
            self.cells, weights, radius, cap, self.stations, workplace, must,
            max_age_hours=SNAPSHOT_MAX_AGE_HOURS,
        )

    def evaluate(self, cell, weights, radius, cap, workplace, must):
        return areas.evaluate(
            cell, weights, radius, cap, self.stations, workplace, must,
            max_age_hours=SNAPSHOT_MAX_AGE_HOURS,
        )

    def clusters(self):
        report = self.repository.read_report("cluster_report.json")
        if not isinstance(report, dict) or report.get("data_version") != self.manifest["built_at"]:
            return dict(
                available=False,
                labels={},
                reason="Rebuild the clustering report on your analysis computer.",
            )
        return report
