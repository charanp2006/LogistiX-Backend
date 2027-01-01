from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import app, settings


@pytest.mark.parametrize(
    "configured,connected,expected",
    [
        (False, False, "unconfigured"),
        (True, False, "unavailable"),
        (True, True, "connected"),
    ],
)
def test_readiness(monkeypatch, configured, connected, expected):
    monkeypatch.setattr(
        settings, "database_url", SecretStr("private") if configured else None
    )
    with patch("app.database.reachable", return_value=connected) as probe:
        response = TestClient(app).get("/health/ready")
        assert response.status_code == (200 if connected else 503)
        assert response.json() == {"database": expected}
        assert probe.called == configured
