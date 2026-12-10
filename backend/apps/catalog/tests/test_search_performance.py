import statistics
import time

import pytest
from rest_framework.test import APIClient

from apps.catalog.models import Barcode, Product, Unit

N = 10_000


@pytest.mark.django_db
def test_search_p95_under_one_second_with_10k_products(owner_client: APIClient):
    unit = Unit.objects.get(code="piece")
    Product.objects.bulk_create(
        Product(
            sku=f"SKU{i:06d}",
            name=f"Product {i} {'Sugar' if i % 7 == 0 else 'Item'}",
            unit=unit,
            retail_price=1000,
            last_cost=800,
        )
        for i in range(N)
    )
    ids = list(Product.objects.order_by("id").values_list("id", flat=True))
    Barcode.objects.bulk_create(Barcode(product_id=pid, code=f"600{pid:09d}") for pid in ids)
    queries = ["sugar", "SKU000042", f"600{ids[5000]:09d}", "Product 99", "zzz", "item", "1", ""]
    timings = []
    for _ in range(6):
        for q in queries:
            start = time.perf_counter()
            resp = owner_client.get("/api/products/search", {"q": q})
            timings.append(time.perf_counter() - start)
            assert resp.status_code == 200
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 1.0, f"p95 was {p95:.3f}s"
