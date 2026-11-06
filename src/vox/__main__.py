"""Project Vox entry point.

Run with:  python -m vox   (from the project root, with PYTHONPATH=src)
"""

from __future__ import annotations

import sys

from vox.interface.main_window import run_ui


def main() -> int:
    return run_ui()


if __name__ == "__main__":
    sys.exit(main())
