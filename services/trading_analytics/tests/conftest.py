"""Test-wide setup.

ST_INTERNAL_SECRET must be set before the ingest and agent apps are imported, because
create_app() reads it at import time. Tests use a fixed value, never the one from deploy/.env.
"""

from __future__ import annotations

import os

os.environ["ST_INTERNAL_SECRET"] = "test-internal-secret"
