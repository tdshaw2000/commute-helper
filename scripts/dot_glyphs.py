"""Read the bold Dot Matrix font's dot patterns for 0-9 and A-Z (except Q).

The page draws a confirmed platform as a block of lit dots with the number left unlit, so it needs
each character's dots. This prints the table that sits between the BOLD_DOTS markers in
commute_helper/static/app.js; tests/test_fonts.py checks the two still match.

Usage: uv run python scripts/dot_glyphs.py
"""

import json
import sys
from pathlib import Path

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

BOLD_FONT = (
    Path(__file__).resolve().parents[1] / "commute_helper" / "static" / "fonts"
) / "dot-matrix-bold.woff2"
# Q is left out: its tail drops below the baseline, so it is not 7 rows like the rest. A platform
# with a Q (none exists on this line) keeps the solid block.
CHARACTERS = "0123456789ABCDEFGHIJKLMNOPRSTUVWXYZ"
PITCH = 819  # font units between dots: every dot is one 819-unit circle on an 819-unit grid
ROWS = 7  # digits and capitals are 7 dots tall, sitting on the baseline


def read_patterns(font_path=BOLD_FONT):
    """Return {character: [7 strings of '#' (dot) and '.' (no dot)]}, top row first."""
    font = TTFont(font_path)
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    patterns = {}
    for char in CHARACTERS:
        glyph = glyphs[cmap[ord(char)]]
        pen = RecordingPen()
        glyph.draw(pen)
        dots, points = set(), []
        for op, args in pen.value:
            if op == "moveTo":
                points = [args[0]]
            elif op in ("closePath", "endPath"):
                x = min(p[0] for p in points) / PITCH
                y = min(p[1] for p in points) / PITCH
                if abs(x - round(x)) > 0.05 or abs(y - round(y)) > 0.05:
                    raise ValueError(f"{char!r}: a dot is off the {PITCH}-unit grid")
                dots.add((round(x), round(y)))
            else:
                points += list(args)
        width = round(glyph.width / PITCH) - 1  # the advance includes one blank column
        if not dots or any(not (0 <= c < width and 0 <= r < ROWS) for c, r in dots):
            raise ValueError(f"{char!r}: dots fall outside {width} x {ROWS}")
        patterns[char] = [
            "".join("#" if (c, ROWS - 1 - r) in dots else "." for c in range(width))
            for r in range(ROWS)
        ]
    return patterns


def render(patterns):
    """The table as it appears in app.js: a JSON object, one character per line."""
    lines = [f"    {json.dumps(char)}: {json.dumps(rows)}" for char, rows in patterns.items()]
    return "{\n" + ",\n".join(lines) + "\n  }"


if __name__ == "__main__":
    sys.stdout.write(render(read_patterns()) + "\n")
