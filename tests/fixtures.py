"""Helpers for loading the recorded and hand-made upstream fixtures."""

import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def load(relative: str):
    return json.loads((FIXTURES / relative).read_text())


def names(folder: str, prefix: str = "") -> list[str]:
    return sorted(p.name for p in (FIXTURES / folder).glob(f"{prefix}*.json"))
