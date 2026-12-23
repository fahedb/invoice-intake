"""Read the text of an uploaded document, so that extracted values can be checked against it.

PDF libraries often return Arabic text in a scrambled order. The words are therefore
rebuilt here from the position of each character on the page.
"""

import ctypes
import io
import unicodedata
from dataclasses import dataclass
from itertools import pairwise
from statistics import median
from threading import Lock

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image

MEDIA_TYPES = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}
MAX_PAGES = 10
PAGE_WIDTH, MAX_PAGE_HEIGHT = 1200, 3000  # pixels in the picture shown to the reviewer
PDFIUM = Lock()  # PDFium must not run in two threads at once


class UnreadableDocument(ValueError):
    pass


@dataclass(frozen=True)
class Document:
    data: bytes
    media_type: str
    lines: tuple[str, ...]  # empty for pictures and scans

    @property
    def has_text(self) -> bool:
        return bool(self.lines)


def read_document(data: bytes) -> Document:
    media_type = next((m for magic, m in MEDIA_TYPES.items() if data.startswith(magic)), None)
    if media_type is None:
        raise UnreadableDocument("Only PDF, PNG and JPEG files are supported.")
    return Document(data, media_type, _pdf_lines(data) if media_type == "application/pdf" else ())


def pdf_picture(data: bytes) -> bytes:
    """All pages as one PNG. Browsers place their own PDF viewer unpredictably inside a page."""
    with PDFIUM:
        pdf = pdfium.PdfDocument(data)
        try:
            pages = [page.render(scale=min(PAGE_WIDTH / page.get_width(), MAX_PAGE_HEIGHT / page.get_height()))
                     .to_pil().convert("RGB") for page in pdf]
        finally:
            pdf.close()
    gap = 16
    picture = Image.new("RGB", (max(p.width for p in pages), sum(p.height + gap for p in pages) - gap), "#e4e9ed")
    top = 0
    for page in pages:
        picture.paste(page, (0, top))
        top += page.height + gap
    output = io.BytesIO()
    picture.save(output, "PNG")
    return output.getvalue()


def _pdf_lines(data: bytes) -> tuple[str, ...]:
    with PDFIUM:
        return _read_pdf(data)


def _read_pdf(data: bytes) -> tuple[str, ...]:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise UnreadableDocument("The PDF is damaged or protected by a password.") from exc
    try:
        if len(pdf) > MAX_PAGES:
            raise UnreadableDocument(f"The PDF has more than {MAX_PAGES} pages.")
        return tuple(line for page in pdf for line in _page_lines(page))
    finally:
        pdf.close()


def _page_lines(page: pdfium.PdfPage) -> list[str]:
    text_page = page.get_textpage()
    x, y = ctypes.c_double(), ctypes.c_double()
    glyphs = []
    for i in range(text_page.count_chars()):
        char = text_page.get_text_range(i, 1)
        if char.strip():
            left, bottom, right, top = text_page.get_charbox(i, loose=True)
            # The baseline is shared by a whole line, even where the font changes inside a word.
            pdfium_c.FPDFText_GetCharOrigin(text_page.raw, i, x, y)
            glyphs.append((char, left, right, y.value, top - bottom))
    rows: list[list[tuple]] = []
    for glyph in sorted(glyphs, key=lambda g: -g[3]):
        if rows and abs(rows[-1][0][3] - glyph[3]) < 0.4 * max(glyph[4], 1):
            rows[-1].append(glyph)
        else:
            rows.append([glyph])
    return [_row_text(row) for row in rows]


def _row_text(row: list[tuple]) -> str:
    row.sort(key=lambda g: g[1])
    gap = 0.15 * median(g[4] for g in row)
    words, current = [], [row[0]]
    for before, glyph in pairwise(row):
        if glyph[1] - before[2] > gap:
            words.append(current)
            current = []
        current.append(glyph)
    words.append(current)
    texts = [_word_text("".join(g[0] for g in word)) for word in words]
    return " ".join(reversed(texts) if any(map(_is_rtl, texts)) else texts)


def _is_rtl(text: str) -> bool:
    return any(unicodedata.bidirectional(c) in ("R", "AL") for c in text)


def _word_text(word: str) -> str:
    """Turn left-to-right glyph order into reading order, keeping numbers as they are."""
    if not _is_rtl(word):
        return unicodedata.normalize("NFKC", word)
    runs: list[str] = []
    for char in word:
        number = char.isdigit()
        if number and runs and runs[-1][-1].isdigit():
            runs[-1] += char
        else:
            runs.append(char)
    return unicodedata.normalize("NFKC", "".join(reversed(runs)))
