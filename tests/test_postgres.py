import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth import identity
from app.main import app


@pytest.mark.skipif(
    os.getenv("LOGISTIX_DISPOSABLE_PG") != "yes",
    reason="requires disposable PostgreSQL",
)
def test_postgres():
    actor = uuid4()
    app.dependency_overrides[identity] = lambda: actor
    try:
        api = TestClient(app)
        result = api.post(
            "/v1/workspaces", json={"name": "Integration", "organization": "Test"}
        )
        assert result.status_code == 200, result.text
        path = "/v1/workspaces/" + result.json()["id"]
        assert api.post(
            path + "/commands",
            json={
                "key": str(uuid4()),
                "action": "vehicle",
                "fields": {"plate": "LX-1", "kind": "Box truck"},
            },
        ).is_success
        assert api.get(path).json()["vehicles"][0]["plate"] == "LX-1"
        actor = uuid4()
        assert api.get(path).status_code == 403
    finally:
        app.dependency_overrides.pop(identity)
