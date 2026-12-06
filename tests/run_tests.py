#!/usr/bin/env python3
"""Run the whole suite: python3 tests/run_tests.py [-k pattern] [-v]

Makes sure this interpreter can import pyvips first, using the same bootstrap the
tools use (uv re-run when pyvips is missing, dyld path fix on macOS), then runs
every tests/test_*.py with unittest.
"""
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

if __name__ == "__main__":
    import _common as C
    C.vips()                       # may re-exec this script under uv / with DYLD_FALLBACK_LIBRARY_PATH
    argv = [sys.argv[0], "discover", "-s", str(HERE), "-p", "test_*.py", *sys.argv[1:]]
    unittest.main(module=None, argv=argv)
