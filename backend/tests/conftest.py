"""Loaded by pytest before any test module: point the app at a throw-away data directory
so no test can ever touch the demo database in backend/data."""
import os
import tempfile

os.environ["RR_DATA_DIR"] = tempfile.mkdtemp(prefix="rr-test-")
os.environ["RR_SIM_TIME_SCALE"] = "1"
