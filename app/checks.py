"""Decide in code whether extracted values can be trusted.

The model reads; this module checks. A value passes only when the words quoted for it are
really in the document, the value is really in those words, and the amounts add up.
"""

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from app.models import AMOUNTS, FIELDS, Extraction, Problem
from app.reader import Document

ROUNDING = Decimal("0.02")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
CURRENCY_SIGNS = {
    "ILS": ("₪", "ils", "nis", 'ש"ח', "שח", "شيكل"), "USD": ("$", "usd"), "EUR": ("€", "eur"),
    "GBP": ("£", "gbp"), "JOD": ("jod", "دينار"), "AED": ("aed", "درهم"), "SAR": ("sar", "ريال"),
}
MONTHS = [
    ("january", "jan", "ינואר", "يناير", "كانون الثاني"), ("february", "feb", "פברואר", "فبراير", "شباط"),
    ("march", "mar", "מרץ", "مارس", "آذار"), ("april", "apr", "אפריל", "أبريل", "نيسان"),
    ("may", "מאי", "مايو", "أيار"), ("june", "jun", "יוני", "يونيو", "حزيران"),
    ("july", "jul", "יולי", "يوليو", "تموز"), ("august", "aug", "אוגוסט", "أغسطس", "آب"),
    ("september", "sep", "ספטמבר", "سبتمبر", "أيلول"), ("october", "oct", "אוקטובר", "أكتوبر", "تشرين الأول"),
    ("november", "nov", "נובמבר", "نوفمبر", "تشرين الثاني"), ("december", "dec", "דצמבר", "ديسمبر", "كانون الأول"),
]


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("٬", ",").replace("٫", ".").casefold()
    text = text.translate(str.maketrans({"״": '"', "׳": "'", "“": '"', "”": '"', "’": "'"}))
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cf", "Mn"))
    return "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in text)


def numbers(text: str) -> set[Decimal]:
    return {Decimal(n.replace(",", "")) for n in NUMBER.findall(normalise(text))}


def words(text: str) -> list[str]:
    return re.findall(r"\w+", normalise(text))


def check(extraction: Extraction, document: Document, today: date | None = None) -> tuple[dict, list[Problem]]:
    """Return the typed values and every reason a person should look at the invoice."""
    values: dict = {}
    problems: list[Problem] = []

    def flag(field: str, code: str, message: str) -> None:
        problems.append(Problem(field=field, code=code, message=message))

    if not document.has_text:
        flag("document", "no_text_layer", "This is a picture or scan, so there is no text to check against.")

    for field in FIELDS:
        found = getattr(extraction, field)
        values[field] = None
        if found.value is None or not found.value.strip():
            flag(field, "missing", "The value was not found in the document.")
            continue
        try:
            values[field] = _typed(field, found.value.strip())
        except ValueError:
            flag(field, "bad_format", f"The value {found.value!r} has the wrong format.")
            continue
        if not document.has_text:
            continue
        if not found.quote or not _in_document(found.quote, document.lines):
            flag(field, "quote_not_in_document", "The quoted words are not in the document.")
        elif not _supports(field, values[field], found.quote):
            flag(field, "value_not_in_quote", "The value does not match the quoted words.")

    amounts = [values[f] for f in AMOUNTS]
    if None not in amounts:
        subtotal, vat, total = amounts
        if abs(subtotal + vat - total) > ROUNDING:
            flag("total", "does_not_add_up", f"{subtotal} + {vat} is {subtotal + vat}, but the total says {total}.")
        if total <= 0:
            flag("total", "not_positive", "The total is zero or negative. This may be a credit note.")
    if values["issue_date"] and values["issue_date"] > (today or date.today()) + timedelta(days=1):
        flag("issue_date", "future_date", "The invoice date is in the future.")
    return values, problems


def _typed(field: str, value: str):
    if field in AMOUNTS:
        try:
            amount = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(value) from exc
        if not amount.is_finite() or abs(amount) >= 10**12 or amount != round(amount, 2):
            raise ValueError(value)
        return amount
    if field == "issue_date":
        return date.fromisoformat(value)
    if field == "currency" and not re.fullmatch("[A-Z]{3}", value):
        raise ValueError(value)
    return value


def _in_document(quote: str, lines: tuple[str, ...]) -> bool:
    """True when one line, or two neighbouring lines, holds every word and number of the quote.

    Order is ignored because mixed right-to-left lines are not always copied in the same order.
    Numbers must match whole: 180 does not match 1,180.
    """
    wanted = words(quote)
    if not wanted:  # only a sign, such as ₪
        sign = normalise(quote).strip()
        return bool(sign) and any(sign in normalise(line) for line in lines)
    for first, second in zip(lines, (*lines[1:], ""), strict=True):
        for candidate in (first, f"{first} {second}"):
            have = words(candidate)
            joined = "".join(have)
            if all(w in have if any(c.isdigit() for c in w) else w in joined for w in wanted):
                return True
    return False


def _supports(field: str, value, quote: str) -> bool:
    if field in AMOUNTS:
        return abs(value) in numbers(quote)
    if field == "issue_date":
        return _date_in(value, normalise(quote))
    if field == "currency":
        return any(sign in normalise(quote) for sign in CURRENCY_SIGNS.get(value, (value.casefold(),)))
    if field == "supplier_name":
        return "".join(words(value)) in "".join(words(quote))
    have = words(quote)
    return all(word in have for word in words(value))


def _date_in(value: date, quote: str) -> bool:
    """Accept day-first and ISO dates, and month-first only when it cannot be read another way."""
    if match := re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", quote):
        return tuple(map(int, match.groups())) == (value.year, value.month, value.day)
    if match := re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)", quote):
        first, second, year = map(int, match.groups())
        year += 2000 if year < 100 else 0
        if (first, second, year) == (value.day, value.month, value.year):
            return True
        return second > 12 and (second, first, year) == (value.day, value.month, value.year)
    named = any(month in quote for month in MONTHS[value.month - 1])
    return named and {Decimal(value.day), Decimal(value.year)} <= numbers(quote)
