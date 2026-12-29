"""
STARAPP AUTOMATED TEST RUNNER
Runs all unit and end-to-end workflow suites.

SAFETY: several suites call `reset_to_seed()` / `clear_all_tables()` which WIPE the database they
are pointed at. To protect the authoritative `data/starapp.db`, this runner copies it to a throw-away
temp directory and points the whole test process at that copy (STARAPP_DB_PATH + DATABASE_URL) BEFORE
any StarApp module is imported. The real database file is never opened for writing by the tests.

Set STARAPP_TEST_USE_REAL_DB=1 only if you deliberately want the old (destructive) behaviour.
"""

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# Add project root to sys.path
sys.path.insert(0, ROOT)

# Pin "today" (IST) for the whole suite: cycle dates and rating windows are compared with it, and a seeded cycle that ends on 2026-12-31 must not
# close itself the day the suite happens to run after that date (see starapp/clock.py). Override with STARAPP_FAKE_TODAY=YYYY-MM-DD.
os.environ.setdefault("STARAPP_FAKE_TODAY", "2026-12-05")


def _isolate_database():
    """Points the test process at a disposable copy of data/starapp.db. Returns the temp dir (or None)."""
    if os.environ.get("STARAPP_TEST_USE_REAL_DB") == "1":
        return None
    real_db = os.path.join(ROOT, "data", "starapp.db")
    baseline = os.path.join(ROOT, "tests", "fixtures", "baseline.sqlite")        # populated demo data: the suites need cycles, badges and history
    source_db = baseline if os.path.exists(baseline) else real_db
    tmp_dir = tempfile.mkdtemp(prefix="starapp_tests_")
    test_db = os.path.join(tmp_dir, "starapp.db")
    if os.path.exists(source_db):
        shutil.copyfile(source_db, test_db)
    os.environ["STARAPP_DB_PATH"] = test_db
    os.environ["DATABASE_URL"] = test_db  # absolute path -> backend/app/core/config.py keeps it as-is
    return tmp_dir


if __name__ == "__main__":
    _tmp = _isolate_database()
    try:
        loader = unittest.TestLoader()
        pattern = sys.argv[1] if len(sys.argv) > 1 else "test_*.py"          # e.g. `python tests/run_tests.py test_ratings*.py` runs just those files (same isolated DB)
        suite = loader.discover("tests", pattern=pattern)
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
    finally:
        if _tmp:
            shutil.rmtree(_tmp, ignore_errors=True)
    sys.exit(0 if result.wasSuccessful() else 1)
