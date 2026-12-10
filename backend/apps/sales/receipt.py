"""Receipt document (M7): everything a printed receipt shows, built from a saved sale.

Kept apart from checkout so a receipt can be rebuilt at any time (reprints) and so the
print view has one place to read from. It is an internal receipt: it never carries a
fiscal verification code, QR code or fiscal receipt number (BR-010).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from apps.core.dates import EAT
from apps.store.models import Setting, Store

from .models import Sale

NOT_FISCAL = "NOT A FISCAL RECEIPT"
COPY = "COPY"


@dataclass(frozen=True)
class ReceiptLine:
    name: str
    qty: Decimal
    unit_code: str
    unit_price: Decimal
    line_discount: Decimal
    line_total: Decimal


@dataclass(frozen=True)
class ReceiptPayment:
    method: str
    amount: Decimal
    tendered: Decimal
    change_given: Decimal
    reference: str
    manually_recorded: bool


@dataclass(frozen=True)
class ReceiptDocument:
    notice: str
    copy_label: str  # "COPY" on a reprint, otherwise empty
    store_name: str
    address: str
    phone: str
    tin: str
    vrn: str
    header: str
    footer: str
    sale_number: str
    status: str
    issued_at: str  # DD/MM/YYYY HH:mm, EAT
    cashier: str
    price_tier: str  # PriceTier: retail or wholesale
    buyer_name: str  # empty when not given (FR-036)
    buyer_id_type: str  # BuyerIdType, or empty
    buyer_id_number: str
    lines: list[ReceiptLine]
    subtotal: Decimal
    sale_discount: Decimal  # the sale-level discount; line discounts are on the lines
    discount_total: Decimal
    vat: list[dict[str, Any]]
    vat_total: Decimal
    total: Decimal
    payments: list[ReceiptPayment]
    change_due: Decimal


def build_receipt(sale: Sale, *, copy: bool = False) -> ReceiptDocument:
    """Build the receipt of `sale` from its stored snapshot. Reads, never writes."""
    store = Store.load()
    settings_ = Setting.load()
    lines = list(sale.lines.all())
    return ReceiptDocument(
        notice=NOT_FISCAL,
        copy_label=COPY if copy else "",
        store_name=store.trading_name or store.legal_name,
        address=store.address,
        phone=store.phone,
        tin=store.tin,
        vrn=store.vrn,
        header=settings_.receipt_header,
        footer=settings_.receipt_footer,
        sale_number=sale.number,
        status=sale.status,
        issued_at=sale.created_at.astimezone(EAT).strftime("%d/%m/%Y %H:%M"),
        cashier=sale.cashier.username,
        price_tier=sale.price_tier,
        buyer_name=sale.buyer_name,
        buyer_id_type=sale.buyer_id_type,
        buyer_id_number=sale.buyer_id_number,
        lines=[
            ReceiptLine(
                name=line.name,
                qty=line.qty,
                unit_code=line.unit_code,
                unit_price=line.unit_price,
                line_discount=line.line_discount,
                line_total=line.line_total,
            )
            for line in lines
        ],
        subtotal=sale.subtotal,
        sale_discount=sum((line.sale_discount_share for line in lines), Decimal("0.00")),
        discount_total=sale.discount_total,
        vat=list(sale.vat_breakdown),
        vat_total=sale.vat_total,
        total=sale.total,
        payments=[
            ReceiptPayment(
                method=p.method.type,
                amount=p.amount,
                tendered=p.tendered,
                change_given=p.change_given,
                reference=p.reference,
                manually_recorded=p.manually_recorded,
            )
            for p in sale.payments.all()
            if not p.is_reversal  # a voided sale's receipt still shows what was paid
        ],
        change_due=sale.change_due,
    )
