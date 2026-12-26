"""Tests for health and readiness endpoints and baseline security headers."""
import uuid

import pytest
from django.test import Client


@pytest.mark.django_db
def test_liveness_returns_ok_and_request_id():
    client = Client()
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "stonecrusher-erp"}
    assert "X-Request-ID" in response
    uuid.UUID(response["X-Request-ID"])


@pytest.mark.django_db
def test_liveness_echoes_valid_client_request_id():
    client = Client()
    custom_id = str(uuid.uuid4())
    response = client.get("/health/live", HTTP_X_REQUEST_ID=custom_id)
    assert response.status_code == 200
    assert response["X-Request-ID"] == custom_id


@pytest.mark.django_db
def test_liveness_replaces_invalid_request_id():
    client = Client()
    response = client.get("/health/live", HTTP_X_REQUEST_ID="not-a-uuid-bad-header")
    assert response.status_code == 200
    assert response["X-Request-ID"] != "not-a-uuid-bad-header"
    uuid.UUID(response["X-Request-ID"])


@pytest.mark.django_db
def test_security_headers_present():
    client = Client()
    response = client.get("/health/live")
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["X-Frame-Options"] == "DENY"
    assert response["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response["Content-Security-Policy"]


@pytest.mark.django_db
def test_readiness_returns_ready_with_working_db_and_cache():
    client = Client()
    response = client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["cache"] == "ok"


@pytest.mark.django_db
def test_api_v1_root_denies_unauthenticated():
    client = Client()
    response = client.get("/api/v1/")
    assert response.status_code in (401, 403)
    data = response.json()
    assert "error" in data
    assert data["error"]["request_id"] == response["X-Request-ID"]
