"""Pytest configuration: ensure the backend package root is importable.

Test modules live in the ``tests`` package and use ``tests.*`` /
``src.*`` imports. Adding the backend directory to ``sys.path`` here makes
``python -m pytest tests/`` work from the backend root on any OS, instead of
relying on the current working directory.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
