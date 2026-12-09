"""The self-hosted Dot Matrix font and its licence (restyle-train-board-dot-matrix task 1.1)."""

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
