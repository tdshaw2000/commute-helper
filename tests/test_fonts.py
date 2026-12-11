"""The self-hosted Dot Matrix font and its licence (restyle-train-board-dot-matrix task 1.1)."""

import json
import re
from pathlib import Path

from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parents[1] / "commute_helper" / "static" / "fonts"


def test_font_files_and_licence_are_shipped():
    for name in ("dot-matrix-regular.woff2", "dot-matrix-bold.woff2", "OFL.txt", "README.md"):
        assert (FONTS / name).is_file(), name
    assert "SIL OPEN FONT LICENSE Version 1.1" in (FONTS / "OFL.txt").read_text()


def test_each_font_names_the_open_font_licence():
    for name, style in (("dot-matrix-regular.woff2", "Regular"), ("dot-matrix-bold.woff2", "Bold")):
        font = TTFont(FONTS / name)
        assert font.flavor == "woff2"
        names = {record.nameID: record.toUnicode() for record in font["name"].names}
        assert names[1] == "Dot Matrix"
        assert names[2] == style
        assert names[13] == "SIL Open Font License"


# --- bold dot patterns for the confirmed platform (restyle-confirmed-platform-dots task 1.1) ---

APP_JS = FONTS.parent / "app.js"
SCRIPT = FONTS.parents[2] / "scripts" / "dot_glyphs.py"


def _dot_glyphs():
    import importlib.util

    spec = importlib.util.spec_from_file_location("dot_glyphs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _committed_table():
    match = re.search(
        r"// BEGIN BOLD_DOTS[^\n]*\n\s*const BOLD_DOTS = (\{.*?\n  \});\n\s*// END BOLD_DOTS",
        APP_JS.read_text(),
        re.S,
    )
    assert match, "BOLD_DOTS table not found in app.js"
    return match.group(1)


def test_committed_dot_table_matches_the_bold_font():
    script = _dot_glyphs()
    from_font = script.read_patterns(FONTS / "dot-matrix-bold.woff2")
    assert _committed_table() == script.render(from_font)
    assert json.loads(_committed_table()) == from_font


def test_dot_patterns_are_seven_rows_of_equal_width():
    table = json.loads(_committed_table())
    assert sorted(table) == sorted("0123456789ABCDEFGHIJKLMNOPRSTUVWXYZ")  # Q has a tail
    for char, rows in table.items():
        assert len(rows) == 7, char
        assert len({len(row) for row in rows}) == 1, char
        assert set("".join(rows)) <= {"#", "."}, char
    assert len(table["3"][0]) == 6
    assert table["3"] == [".####.", "##..##", "....##", "..###.", "....##", "##..##", ".####."]


def test_dot_table_credits_the_font_and_its_licence():
    text = APP_JS.read_text()
    head = text[text.index("// BEGIN BOLD_DOTS") - 400 : text.index("// BEGIN BOLD_DOTS")]
    assert "Daniel Hart" in head and "SIL Open Font License" in head
    assert "scripts/dot_glyphs.py" in head
