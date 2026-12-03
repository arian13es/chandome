"""Module entrypoint: `python -m chandome`."""

from __future__ import annotations

import sys

from chandome.ui.app import run_app

if __name__ == "__main__":
    sys.exit(run_app())
