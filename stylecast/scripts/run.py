"""Run from an independently mounted Skill, without installing the package."""

import sys
from pathlib import Path

if __name__ == "__main__":
    # Prefer this copy when several versions of the skill are installed.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from stylecast.scripts.cli import main

    raise SystemExit(main())
