import copy
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.checks import check
from app.models import Extraction
from app.reader import UnreadableDocument, read_document

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ANSWERS = json.loads((SAMPLES / "answers.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 22)


def run(name="he-office-supplies.pdf", **changes):
    answer = copy.deepcopy(ANSWERS[name])
    for field, change in changes.items():
        answer[field].update(change)
    values, problems = check(Extraction.model_validate(answer), read_document((SAMPLES / name).read_bytes()), TODAY)
    return values, {(p.field, p.code) for p in problems}


@pytest.mark.parametrize("name,total,day", [
    ("he-office-supplies.pdf", "1180.00", date(2026, 12, 3)),
    ("ar-catering.pdf", "2360.00", date(2026, 12, 15)),
    ("en-hosting.pdf", "531.00", date(2026, 12, 18)),
])
def test_correct_answers_pass_in_all_three_languages(name, total, day):
    values, problems = run(name)
    assert problems == set()
    assert (values["total"], values["issue_date"]) == (Decimal(total), day)


def test_invented_amount_is_caught():
    assert ("total", "value_not_in_quote") in run(total={"value": "1190.00"})[1]


def test_invented_quote_is_caught():
    assert ("total", "quote_not_in_document") in run(total={"value": "9.00", "quote": "סה\"כ לתשלום: ₪9.00"})[1]


def test_part_of_a_number_is_not_a_match():
    # 180.00 is printed inside 1,180.00. Quoting the total line must not support a total of 180.
    assert ("total", "value_not_in_quote") in run(total={"value": "180.00"})[1]


def test_swapped_day_and_month_is_caught():
    assert ("issue_date", "value_not_in_quote") in run(issue_date={"value": "2026-03-12"})[1]


def test_wrong_currency_is_caught():
    assert ("currency", "value_not_in_quote") in run(currency={"value": "USD"})[1]


def test_currency_sign_alone_is_enough():
    assert run(currency={"quote": "₪"})[1] == set()
    assert ("currency", "quote_not_in_document") in run(currency={"value": "EUR", "quote": "€"})[1]


def test_wrong_invoice_number_and_supplier_are_caught():
    problems = run(invoice_number={"value": "2026-1043"}, supplier_name={"value": "חברה אחרת"})[1]
    assert {("invoice_number", "value_not_in_quote"), ("supplier_name", "value_not_in_quote")} <= problems


def test_missing_and_malformed_values_are_caught():
    problems = run(supplier_tax_id={"value": None, "quote": None}, vat_amount={"value": "18%"})[1]
    assert {("supplier_tax_id", "missing"), ("vat_amount", "bad_format")} <= problems


def test_total_that_does_not_add_up_goes_to_review():
    assert run("he-wrong-total.pdf")[1] == {("total", "does_not_add_up")}


def test_scan_always_goes_to_review():
    assert run("he-scan.png")[1] == {("document", "no_text_layer")}


def test_other_file_types_and_damaged_pdfs_are_refused():
    for data in (b"hello", b"%PDF-1.7 broken"):
        with pytest.raises(UnreadableDocument):
            read_document(data)
