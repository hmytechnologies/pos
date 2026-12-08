from typing import TYPE_CHECKING, Any

from django.db import connection

from .adapters import FiscalAdapter
from .models import FiscalSubmission, SubmissionKind

if TYPE_CHECKING:
    from apps.sales.models import Sale


def enqueue_sale(adapter: FiscalAdapter, sale: "Sale", payload: dict[str, Any]) -> FiscalSubmission:
    """Write the sale's outbox row. Must run in the sale's own transaction (D9)."""
    assert connection.in_atomic_block, "enqueue_sale must run inside the sale transaction"
    return FiscalSubmission.objects.create(
        kind=SubmissionKind.SALE,
        sale=sale,
        adapter=adapter.code,
        status=adapter.outbox_status,
        payload=payload,
    )


def enqueue_void(adapter: FiscalAdapter, sale: "Sale", payload: dict[str, Any]) -> FiscalSubmission:
    """Write the void's outbox row. Must run in the void's own transaction (D9)."""
    assert connection.in_atomic_block, "enqueue_void must run inside the void transaction"
    return FiscalSubmission.objects.create(
        kind=SubmissionKind.VOID,
        sale=sale,
        adapter=adapter.code,
        status=adapter.outbox_status,
        payload=payload,
    )
