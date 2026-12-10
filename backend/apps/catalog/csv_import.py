"""Product CSV import (M13): parse and check a file, then create its valid rows.

Preview and confirm both run `check_file` on the uploaded bytes; confirm runs it again
inside the transaction that creates the products, so a SKU taken since the preview is
reported, not imported (D18). Only new products are created; existing ones are never
changed.

Row numbers count the header as row 1, as a spreadsheet shows them.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, connection, transaction
from django.db.models.functions import Lower
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.permissions import has_permission
from apps.core.exceptions import Conflict
from apps.inventory import services as inventory_services
from apps.store.models import AuditLog
from apps.tax.models import TaxCategory

from .models import Barcode, Category, Product, Unit

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
BARCODE_SEPARATOR = "|"
_BATCH = 1000
_IMPORT_LOCK = 0x50524F44  # pg_advisory_xact_lock key for product imports


@dataclass(frozen=True)
class Column:
    name: str
    label: str  # the template's header; the name is accepted too, as older files use it
    required: bool
    description: str
    example: str


COLUMNS: tuple[Column, ...] = (
    Column("sku", "SKU", True, "Unique product code, up to 64 characters.", "SUG-1KG"),
    Column("name", "Product name", True, "Product name, up to 200 characters.", "Sugar 1kg"),
    Column(
        "barcodes",
        "Barcodes",
        False,
        f"Barcodes separated by {BARCODE_SEPARATOR}. Each is unique across all products. "
        "Format the column as Text in Excel, or long barcodes turn into 6.00123E+12.",
        "6001234567890|6001234567891",
    ),
    Column(
        "category",
        "Category",
        False,
        "Category name. A name that does not exist yet is created.",
        "Groceries",
    ),
    Column("unit", "Unit", True, "Sale unit code: piece, kg, litre, box or carton.", "piece"),
    Column(
        "retail_price",
        "Retail price (TZS)",
        True,
        "Selling price in TZS, VAT included. Digits with an optional . and up to 2 decimals; "
        "no commas. 0 is allowed only when zero prices are confirmed.",
        "2500",
    ),
    Column(
        "cost",
        "Cost (TZS)",
        False,
        "Cost in TZS, same format as Retail price. Blank means 0.",
        "2000",
    ),
    Column(
        "tax_category",
        "Tax category",
        True,
        "standard, special, zero_rated, exempt or non_vat.",
        "standard",
    ),
    Column(
        "min_stock",
        "Low-stock level",
        False,
        "Low-stock level, up to 3 decimals. Blank means 0.",
        "5",
    ),
    Column(
        "opening_qty",
        "Opening stock",
        False,
        "Opening stock. Whole numbers unless the unit allows fractions (kg, litre). "
        "Blank or 0 records none. Needs the receive_stock permission.",
        "50",
    ),
)
_BY_NAME = {c.name: c for c in COLUMNS}
REQUIRED = tuple(c.name for c in COLUMNS if c.required)

EXAMPLE_ROWS: tuple[dict[str, str], ...] = (
    {c.name: c.example for c in COLUMNS} | {"sku": "EXAMPLE-SUG-1KG"},
    {
        "sku": "EXAMPLE-RICE-KG",
        "name": "Rice (loose)",
        "barcodes": "",
        "category": "Groceries",
        "unit": "kg",
        "retail_price": "3200",
        "cost": "2800",
        "tax_category": "zero_rated",
        "min_stock": "10.5",
        "opening_qty": "25.250",
    },
)
_EXAMPLE_SKUS = {r["sku"].lower() for r in EXAMPLE_ROWS}

_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
_SCIENTIFIC = re.compile(r"^\d+(\.\d+)?[eE][+-]?\d+$")
_MONEY_MAX = Decimal("1e12")  # numeric(14,2)
_QTY_MAX = Decimal("1e9")  # numeric(12,3)


class ImportFileError(ValidationError):
    """The file as a whole cannot be read (400). Row problems are reported per row."""


def template_csv() -> str:
    """The downloadable template: the header and two example rows."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(c.label for c in COLUMNS)
    writer.writerows([r[c.name] for c in COLUMNS] for r in EXAMPLE_ROWS)
    return out.getvalue()


@dataclass
class RowError:
    row: int
    column: str
    message: str


@dataclass
class ImportRow:
    row: int
    sku: str
    name: str
    barcodes: list[str]
    category: str | None
    unit: Unit
    retail_price: Decimal
    cost: Decimal
    tax_category: str
    min_stock: Decimal
    opening_qty: Decimal | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "row": self.row,
            "sku": self.sku,
            "name": self.name,
            "barcodes": self.barcodes,
            "category": self.category,
            "unit": self.unit.code,
            "retail_price": str(self.retail_price),
            "cost": str(self.cost),
            "tax_category": self.tax_category,
            "min_stock": str(self.min_stock),
            "opening_qty": None if self.opening_qty is None else str(self.opening_qty),
        }


@dataclass
class CheckedFile:
    total_rows: int
    rows: list[ImportRow]
    errors: list[RowError]
    new_categories: list[str]

    @property
    def skipped_rows(self) -> int:
        return len({e.row for e in self.errors})


@dataclass
class ImportResult:
    checked: CheckedFile
    products: list[tuple[int, Product]] = field(default_factory=list)  # (row, product)
    opening_movements: int = 0


def _header_key(raw: str) -> str:
    return raw.strip().lower().replace(" ", "_").replace("-", "_")


_BY_HEADER = {_header_key(h): c.name for c in COLUMNS for h in (c.name, c.label)}


def _labels(names: list[str]) -> str:
    return ", ".join(_BY_NAME[n].label for n in names)


def _read(data: bytes) -> list[tuple[int, dict[str, str]]]:
    """(row number, values by column) for each non-blank data row."""
    if len(data) > MAX_BYTES:
        raise ImportFileError({"file": [f"The file is over {MAX_BYTES // (1024 * 1024)} MB."]})
    try:
        text = data.decode("utf-8-sig")  # strips a UTF-8 BOM
    except UnicodeDecodeError as exc:
        raise ImportFileError(
            {"file": ["The file is not UTF-8 text. In Excel, save it as 'CSV UTF-8'."]}
        ) from exc
    if "\x00" in text:  # Postgres text cannot hold NUL; the product form refuses it too
        raise ImportFileError({"file": ["The file contains NUL characters; it is not a CSV."]})
    reader = csv.reader(io.StringIO(text, newline=""))  # accepts LF and CRLF
    try:
        header = next(reader, None)
        if header is None or not any(h.strip() for h in header):
            raise ImportFileError({"file": ["The file is empty."]})
        keys = [_BY_HEADER.get(_header_key(h), _header_key(h)) for h in header]
        unknown = [h for h, k in zip(header, keys, strict=True) if k and k not in _BY_NAME]
        if unknown:
            raise ImportFileError(
                {"file": [f"Unknown column(s): {', '.join(unknown)}. Use the template's columns."]}
            )
        dupes = sorted({k for k in keys if k and keys.count(k) > 1})
        if dupes:
            raise ImportFileError({"file": [f"Column(s) listed twice: {_labels(dupes)}."]})
        missing = [c for c in REQUIRED if c not in keys]
        if missing:
            raise ImportFileError({"file": [f"Missing required column(s): {_labels(missing)}."]})
        rows: list[tuple[int, dict[str, str]]] = []
        for number, values in enumerate(reader, start=2):
            if not any(v.strip() for v in values):
                continue  # blank lines, and Excel's trailing ",,,," rows
            if len(rows) == MAX_ROWS:
                raise ImportFileError({"file": [f"The file has more than {MAX_ROWS} rows."]})
            extra = values[len(keys) :]
            record = {k: v for k, v in zip(keys, values, strict=False) if k}
            if any(v.strip() for v in extra):
                record["__extra__"] = str(len(values))
            rows.append((number, record))
    except csv.Error as exc:
        raise ImportFileError({"file": [f"Row {reader.line_num}: {exc}."]}) from exc
    if not rows:
        raise ImportFileError({"file": ["The file has no product rows."]})
    return rows


def _number(
    text: str, *, places: int, maximum: Decimal, allow_negative: bool = False
) -> tuple[Decimal | None, str | None]:
    if not _NUMBER.match(text):
        return None, "Must be a number such as 2500 or 2500.50, without commas."
    value = Decimal(text)
    if value < 0 and not allow_negative:
        return None, "Cannot be negative."
    if abs(value) >= maximum:  # first: quantize raises on more digits than the context has
        return None, "Too large."
    if value != value.quantize(Decimal(1).scaleb(-places)):
        return None, f"At most {places} decimal places."
    return value, None


def _excel_mangled(text: str) -> bool:
    return bool(_SCIENTIFIC.match(text))


def check_file(data: bytes, actor: User, *, confirm_zero_price: bool = False) -> CheckedFile:
    """Read the CSV and check every row against the catalog. Saves nothing.

    Every row sharing a SKU or barcode with another row is flagged, so neither copy is
    imported by mistake."""
    records = _read(data)
    units = {u.code.lower(): u for u in Unit.objects.all()}
    categories = {c.name.lower(): c.name for c in Category.objects.all()}
    tax_categories = {c.value for c in TaxCategory}
    can_open = has_permission(actor, "receive_stock")

    errors: list[RowError] = []
    parsed: list[ImportRow] = []
    bad_rows: set[int] = set()

    def err(row: int, column: str, message: str) -> None:
        errors.append(RowError(row, column, message))
        bad_rows.add(row)

    for number, rec in records:
        if "__extra__" in rec:
            err(number, "", f"The row has {rec['__extra__']} values; the header has fewer.")
        get = {k: (rec.get(k) or "").strip() for k in _BY_NAME}
        for col in REQUIRED:
            if not get[col]:
                err(number, col, "Required.")

        sku = get["sku"]
        if sku:
            if len(sku) > 64:
                err(number, "sku", "At most 64 characters.")
            elif _excel_mangled(sku):
                err(number, "sku", "Looks changed by Excel; format the column as Text.")
            elif sku.lower() in _EXAMPLE_SKUS:
                err(number, "sku", "This is the template's example row; delete it.")
        name = get["name"]
        if len(name) > 200:
            err(number, "name", "At most 200 characters.")

        codes: list[str] = []
        for code in (c.strip() for c in get["barcodes"].split(BARCODE_SEPARATOR)):
            if not code:
                continue
            if len(code) > 64:
                err(number, "barcodes", f"Barcode {code[:20]}… is over 64 characters.")
            elif _excel_mangled(code):
                err(
                    number,
                    "barcodes",
                    f"Barcode {code} looks changed by Excel; format the column as Text.",
                )
            elif code in codes:
                err(number, "barcodes", f"Barcode {code} is listed twice.")
            else:
                codes.append(code)

        category = get["category"] or None
        if category and len(category) > 100:
            err(number, "category", "At most 100 characters.")

        unit = units.get(get["unit"].lower()) if get["unit"] else None
        if get["unit"] and unit is None:
            err(number, "unit", f"Unknown unit {get['unit']}. Use one of: {', '.join(units)}.")

        tax = get["tax_category"].lower()
        if tax and tax not in tax_categories:
            err(
                number,
                "tax_category",
                f"Unknown tax category {get['tax_category']}. "
                f"Use one of: {', '.join(sorted(tax_categories))}.",
            )

        price: Decimal | None = None
        if get["retail_price"]:
            price, problem = _number(get["retail_price"], places=2, maximum=_MONEY_MAX)
            if problem:
                err(number, "retail_price", problem)
            elif price == 0 and not confirm_zero_price:
                err(
                    number,
                    "retail_price",
                    'Price is 0. Tick "Allow zero retail prices" to import it.',
                )
        cost = Decimal(0)
        if get["cost"]:
            value, problem = _number(get["cost"], places=2, maximum=_MONEY_MAX)
            if problem:
                err(number, "cost", problem)
            else:
                cost = value or Decimal(0)
        min_stock = Decimal(0)
        if get["min_stock"]:
            value, problem = _number(get["min_stock"], places=3, maximum=_QTY_MAX)
            if problem:
                err(number, "min_stock", problem)
            else:
                min_stock = value or Decimal(0)
        opening: Decimal | None = None
        if get["opening_qty"]:
            value, problem = _number(get["opening_qty"], places=3, maximum=_QTY_MAX)
            if problem:
                err(number, "opening_qty", problem)
            elif value:
                if unit is not None and not unit.allows_fraction and value != int(value):
                    err(number, "opening_qty", f"{unit.code} is counted in whole numbers.")
                elif not can_open:
                    err(number, "opening_qty", "Opening stock needs the receive_stock permission.")
                else:
                    opening = value

        if number in bad_rows or unit is None or price is None:
            continue
        parsed.append(
            ImportRow(
                row=number,
                sku=sku,
                name=name,
                barcodes=codes,
                category=category,
                unit=unit,
                retail_price=price,
                cost=cost,
                tax_category=tax,
                min_stock=min_stock,
                opening_qty=opening,
            )
        )

    # Clashes are checked on every row that has a SKU or barcodes, even one with other
    # errors, so the user sees all of a row's problems at once.
    sku_rows: dict[str, list[int]] = {}
    code_rows: dict[str, list[int]] = {}
    for number, rec in records:
        sku = (rec.get("sku") or "").strip()
        if sku:
            sku_rows.setdefault(sku.lower(), []).append(number)
        seen: set[str] = set()
        for code in (c.strip() for c in (rec.get("barcodes") or "").split(BARCODE_SEPARATOR)):
            if code and code not in seen:
                seen.add(code)
                code_rows.setdefault(code, []).append(number)

    sku_owner = dict(
        Product.objects.annotate(lsku=Lower("sku"))
        .filter(lsku__in=list(sku_rows))
        .values_list("lsku", "name")
    )
    code_owner = dict(
        Barcode.objects.filter(code__in=list(code_rows)).values_list("code", "product__name")
    )

    def others(rows: list[int], number: int) -> str:
        return ", ".join(str(r) for r in rows if r != number)

    for key, rows in sku_rows.items():
        for number in rows:
            if key in sku_owner:
                err(number, "sku", f"SKU already belongs to {sku_owner[key]}.")
            if len(rows) > 1:
                err(number, "sku", f"The same SKU is also in row {others(rows, number)}.")
    for code, rows in code_rows.items():
        for number in rows:
            if code in code_owner:
                err(number, "barcodes", f"Barcode {code} already belongs to {code_owner[code]}.")
            if len(rows) > 1:
                err(
                    number,
                    "barcodes",
                    f"Barcode {code} is also in row {others(rows, number)}.",
                )

    valid = [r for r in parsed if r.row not in bad_rows]
    new_categories: dict[str, str] = {}
    for r in valid:
        if r.category and r.category.lower() not in categories:
            new_categories.setdefault(r.category.lower(), r.category)
    errors.sort(key=lambda e: e.row)  # stable: a row's errors keep column order
    return CheckedFile(
        total_rows=len(records),
        rows=valid,
        errors=errors,
        new_categories=list(new_categories.values()),
    )


def _snapshot(product: Product, codes: list[str], row: int) -> dict[str, Any]:
    return {
        "sku": product.sku,
        "name": product.name,
        "category": product.category_id,
        "unit": product.unit_id,
        "retail_price": str(product.retail_price),
        "last_cost": str(product.last_cost),
        "min_stock": str(product.min_stock),
        "tax_category": product.tax_category,
        "is_active": product.is_active,
        "barcodes": sorted(codes),
        "source": "csv_import",
        "row": row,
    }


def import_products(actor: User, data: bytes, *, confirm_zero_price: bool = False) -> ImportResult:
    """Check the file again and create its valid rows in one transaction, with their
    barcodes, any new categories, opening stock and one `product.create` audit row each.
    Rows with errors are skipped and listed."""
    try:
        with transaction.atomic():
            # One import at a time: two files inserting the same SKUs or categories in
            # different orders would deadlock. Waiting here also means the check below
            # sees what the other import committed and reports it per row.
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_IMPORT_LOCK])
            checked = check_file(data, actor, confirm_zero_price=confirm_zero_price)
            return _create(actor, checked)
    except IntegrityError as exc:
        # Another request created one of the file's SKUs, barcodes or categories after
        # the check above read them.
        raise Conflict(
            "A product, barcode or category in this file was created meanwhile. Preview again."
        ) from exc


def _create(actor: User, checked: CheckedFile) -> ImportResult:
    result = ImportResult(checked=checked)
    if not checked.rows:
        return result
    category_ids = {c.name.lower(): c.pk for c in Category.objects.all()}
    new = Category.objects.bulk_create([Category(name=n) for n in checked.new_categories])
    category_ids |= {c.name.lower(): c.pk for c in new}

    products = Product.objects.bulk_create(
        [
            Product(
                sku=r.sku,
                name=r.name,
                category_id=category_ids[r.category.lower()] if r.category else None,
                unit=r.unit,
                retail_price=r.retail_price,
                last_cost=r.cost,
                min_stock=r.min_stock,
                tax_category=r.tax_category,
                is_active=True,
            )
            for r in checked.rows
        ],
        batch_size=_BATCH,
    )
    Barcode.objects.bulk_create(
        [
            Barcode(product=p, code=code)
            for p, r in zip(products, checked.rows, strict=True)
            for code in r.barcodes
        ],
        batch_size=_BATCH,
    )
    result.products = [(r.row, p) for p, r in zip(products, checked.rows, strict=True)]
    result.opening_movements = inventory_services.record_opening_stock_for_new_products(
        actor,
        [
            (p, r.opening_qty)
            for p, r in zip(products, checked.rows, strict=True)
            if r.opening_qty is not None
        ],
        reference_type="ProductImport",
    )
    AuditLog.objects.bulk_create(
        [
            AuditLog(
                actor=actor,
                action="category.create",
                object_type="Category",
                object_id=str(c.pk),
                after={"name": c.name, "source": "csv_import"},
            )
            for c in new
        ]
        + [
            AuditLog(
                actor=actor,
                action="product.create",
                object_type="Product",
                object_id=str(p.pk),
                after=_snapshot(p, r.barcodes, r.row),
            )
            for p, r in zip(products, checked.rows, strict=True)
        ],
        batch_size=_BATCH,
    )
    return result
