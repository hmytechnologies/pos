import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_health_reports_database_up() -> None:
    response = APIClient().get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}
