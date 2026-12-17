"""Tests never touch the user's data/: point Subber at a temporary data folder
before any app module is imported."""

import os
import tempfile

os.environ["SUBBER_DATA_DIR"] = tempfile.mkdtemp(prefix="subber-test-data-")
