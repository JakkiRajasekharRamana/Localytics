"""Localytics API: one FastAPI service for the web map (app object: api.main:app).

The domain modules (areas, config, data_store, ...) live at the repository root, so the root is put
on sys.path here; that keeps `uvicorn api.main:app` working from any directory.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
