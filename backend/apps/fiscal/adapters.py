"""The fiscal seam (D9). Release 2 adds ZRA and TRA adapters here; checkout stays as it is."""

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Protocol

from apps.store.models import FiscalProviderConfig

from .models import FiscalStatus


@dataclass(frozen=True)
class FiscalResult:
    status: str
    receipt_number: str = ""
    verification_code: str = ""
    qr_data: str = ""
    response: dict[str, Any] = field(default_factory=dict)


class FiscalAdapter(Protocol):
    code: str
    # Status of a new outbox row: `pending` when a sender must submit it later.
    outbox_status: str

    def submit_sale(self, payload: dict[str, Any]) -> FiscalResult: ...

    def submit_void(self, payload: dict[str, Any]) -> FiscalResult: ...

    def daily_close(self, day: dt.date) -> FiscalResult: ...


class NotConfiguredAdapter:
    """R1: the store issues fiscal receipts from its own device; nothing is sent."""

    code = "not_configured"
    outbox_status = FiscalStatus.NOT_CONFIGURED.value

    def submit_sale(self, payload: dict[str, Any]) -> FiscalResult:
        return FiscalResult(status=FiscalStatus.NOT_CONFIGURED)

    def submit_void(self, payload: dict[str, Any]) -> FiscalResult:
        return FiscalResult(status=FiscalStatus.NOT_CONFIGURED)

    def daily_close(self, day: dt.date) -> FiscalResult:
        return FiscalResult(status=FiscalStatus.NOT_CONFIGURED)


def get_adapter() -> FiscalAdapter:
    """The adapter for the store's provider setting. R2 also keys it on jurisdiction."""
    provider = FiscalProviderConfig.load().provider
    if provider == FiscalProviderConfig.Provider.NOT_CONFIGURED:
        return NotConfiguredAdapter()
    raise RuntimeError(f"No fiscal adapter for provider {provider!r}.")
