# Dot Matrix font

`dot-matrix-regular.woff2` and `dot-matrix-bold.woff2` are "Dot Matrix" by Daniel Hart, licensed
under the SIL Open Font License 1.1 (see `OFL.txt`; the licence is also named in each font's name
table). No Reserved Font Name is declared.

- Source: https://github.com/DanielHartUK/Dot-Matrix-Typeface
- Commit: `9d6d28877b368023ead04139be9e4e2e9172dfab` (master on 2026-12-09)
- Files: `Dot Matrix Regular.ttf` (sha256 `230b5647...a596`) and `Dot Matrix Bold.ttf`
  (sha256 `02248d27...cc8e`)

Converted to woff2 unchanged (no subsetting) with fontTools:

```sh
uv run --no-project --with fonttools --with brotli python -c '
from fontTools.ttLib import TTFont
for src, dst in [("Dot Matrix Regular.ttf", "dot-matrix-regular.woff2"),
                 ("Dot Matrix Bold.ttf", "dot-matrix-bold.woff2")]:
    font = TTFont(src); font.flavor = "woff2"; font.save(dst)'
```

The font covers ASCII plus dashes and curly quotes only: board text avoids arrows, middle dots and
ellipses.
