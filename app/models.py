from pydantic import BaseModel, ConfigDict, Field
from decimal import Decimal
from datetime import date

class Item(BaseModel):
    model_config = ConfigDict(extra='forbid')
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None

class Invoice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    invoice_number: str | None = None
    invoice_date: date | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    currency: str | None = None
    line_items: list[Item] = Field(default_factory=list, max_length=5000)

class Correction(BaseModel):
    invoice: Invoice
    version: int = Field(ge=1)
    reason: str = Field(min_length=3,max_length=500)
