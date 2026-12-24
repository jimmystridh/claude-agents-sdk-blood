"""Writes unicode_tables.blood and fixtures/unicode_normalization.txt from Python's unicodedata.

Run it with `uv run --no-project --python 3.13 python tools/make_unicode_tables.py`. Python 3.13 has
Unicode 15.1, and the header of the result names the version used.
"""

import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HANGUL = range(0xAC00, 0xD7A4)
SCALARS = [c for c in range(sys.maxunicode + 1) if not 0xD800 <= c < 0xE000]


def digits(number: int, width: int) -> str:
    """`number` in base 64, most significant digit first, with '0' as zero."""
    assert number < 64**width
    return "".join(chr(48 + (number >> 6 * i & 63)) for i in reversed(range(width)))


def ranges(value_of) -> list[tuple[int, int, int]]:
    found: list[tuple[int, int, int]] = []
    for c in range(sys.maxunicode + 1):
        value = value_of(c)
        if value:
            if found and found[-1][1] == c - 1 and found[-1][2] == value:
                found[-1] = (found[-1][0], c, value)
            else:
                found.append((c, c, value))
    return found


def decompositions() -> tuple[str, str]:
    pool: list[int] = []
    places: dict[tuple[int, ...], int] = {}
    rows = []
    for c in SCALARS:
        if c in HANGUL:
            continue
        canonical = [ord(x) for x in unicodedata.normalize("NFD", chr(c))]
        compatible = [ord(x) for x in unicodedata.normalize("NFKD", chr(c))]
        canonical = [] if canonical == [c] else canonical
        compatible = [] if compatible in ([c], canonical) else compatible
        if not canonical and not compatible:
            continue
        text = tuple(canonical + compatible)
        if text not in places:
            places[text] = len(pool)
            pool.extend(text)
        rows.append(digits(c, 4) + digits(places[text], 3) + digits(len(canonical), 1) + digits(len(compatible), 1))
    return "".join(rows), "".join(digits(c, 4) for c in pool)


def compositions() -> str:
    rows = []
    for c in SCALARS:
        parts = unicodedata.decomposition(chr(c)).split()
        if c in HANGUL or len(parts) != 2 or parts[0].startswith("<"):
            continue
        if unicodedata.normalize("NFC", chr(c)) == chr(c):
            rows.append((int(parts[0], 16), int(parts[1], 16), c))
    return "".join(digits(a, 4) + digits(b, 4) + digits(c, 4) for a, b, c in sorted(rows))


def main() -> None:
    index, pool = decompositions()
    classes = ranges(lambda c: unicodedata.combining(chr(c)))
    unseen = ranges(lambda c: unicodedata.category(chr(c)) in ("Cf", "Co", "Cn"))
    tables = {
        "DECOMPOSITIONS": index,
        "DECOMPOSED": pool,
        "COMPOSITIONS": compositions(),
        "COMBINING_CLASSES": "".join(digits(a, 4) + digits(b, 4) + digits(v, 2) for a, b, v in classes),
        "UNSEEN": "".join(digits(a, 4) + digits(b, 4) for a, b, _ in unseen),
    }
    lines = [
        "namespace claude_agents",
        "",
        f"// Unicode {unicodedata.unidata_version}, written by tools/make_unicode_tables.py; normalize.blood reads it.",
        "// Every number is in base 64 with '0' as zero, and every table is sorted.",
        "// Derived from the Unicode Character Database, under the Unicode License v3.",
        "",
    ]
    lines += [f'priv const {name}: str = r"{text}"' for name, text in tables.items()]
    (ROOT / "unicode_tables.blood").write_text("\n".join(lines) + "\n", encoding="utf-8")

    samples = [chr(c) for c in SCALARS if c % 7 == 0 and unicodedata.normalize("NFKC", chr(c)) != chr(c)]
    samples += ["e\u0301", "a\u0323\u0307", "a\u0307\u0323", "\u1100\u1161\u11a8", "\uac00\u11a8", "o\u0308\u0304", "\u0344", "ﬁn\u0327\u0301"]
    rows = []
    for s in samples:
        texts = (s, unicodedata.normalize("NFC", s), unicodedata.normalize("NFKC", s))
        rows.append(";".join(" ".join(f"{ord(c):X}" for c in text) for text in texts))
    (ROOT / "fixtures").mkdir(exist_ok=True)
    (ROOT / "fixtures/unicode_normalization.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
