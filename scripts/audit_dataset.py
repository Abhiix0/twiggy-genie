"""Run the shared dataset audit with only the Python standard library."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "server"))

from twiggy.catalogue.source import SOURCE as SOURCE
from twiggy.catalogue.source import audit as audit
from twiggy.catalogue.source import main

if __name__ == "__main__":
    sys.exit(main())
