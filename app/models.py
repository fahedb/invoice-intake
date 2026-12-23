from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

FIELDS = ("supplier_name", "supplier_tax_id", "invoice_number", "issue_date",
          "currency", "subtotal", "vat_amount", "total")
AMOUNTS = ("subtotal", "vat_amount", "total")


class Found(BaseModel):
    value: str | None = Field(description="The value, or null when the document does not show it.")
    quote: str | None = Field(description="The words copied from the document that show the value.")


class Extraction(BaseModel):
    """What the model reports. Nothing here is trusted until app.checks has compared it."""

    supplier_name: Found
    supplier_tax_id: Found
    invoice_number: Found
    issue_date: Found = Field(description="value as YYYY-MM-DD")
    currency: Found = Field(description="value as an ISO 4217 code such as ILS or USD")
    subtotal: Found = Field(description="Amount before VAT, value as a plain decimal: 1234.50")
    vat_amount: Found = Field(description="VAT amount, not the rate, value as a plain decimal")
    total: Found = Field(description="Amount to pay including VAT, value as a plain decimal")


class Problem(BaseModel):
    field: str
    code: str
    message: str


class Corrections(BaseModel):
    supplier_name: str | None = None
    supplier_tax_id: str | None = None
    invoice_number: str | None = None
    issue_date: date | None = None
    currency: str | None = Field(None, pattern="^[A-Z]{3}$")
    subtotal: Decimal | None = None
    vat_amount: Decimal | None = None
    total: Decimal | None = None


class Review(BaseModel):
    decision: Literal["approve", "reject"]
    corrections: Corrections = Corrections()
    note: str = Field("", max_length=1000)
