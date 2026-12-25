"""Import the generated files from where the plugin keeps them."""
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
for folder in ("adapters/toolkit/python-stdlib", "adapters/language/catalog", "core"):
    sys.path.insert(0, str(PLUGIN / folder))
