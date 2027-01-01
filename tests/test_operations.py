from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth import local_engine
from app.main import app, settings


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "local_path", str(tmp_path / "test.sqlite"))
    monkeypatch.setattr(settings, "database_url", None)
    monkeypatch.setattr(settings, "environment", "test")

    def account(name):
        client = TestClient(app)
        login = client.post(
            "/v1/local/login",
            json={
                "email": name + "@example.com",
                "password": "testing-account",
                "register": True,
            },
        )
        client.headers["Authorization"] = "Bearer " + login.json()["token"]
        return client

    yield account
    local_engine(settings.local_path).dispose()
    local_engine.cache_clear()


def command(client, path, action, **fields):
    result = client.post(
        path + "/commands",
        json={"key": str(uuid4()), "action": action, "fields": fields},
    )
    assert result.status_code == 200, result.text
    return result.json()


def test_dispatch(accounts):
    admin, driver, other = map(accounts, ["admin", "driver", "other"])
    path = (
        "/v1/workspaces/"
        + admin.post(
            "/v1/workspaces", json={"organization": "Fleet", "name": "Admin"}
        ).json()["id"]
    )
    assert other.get(path).status_code == 403
    invite = command(admin, path, "invite", role="driver")["invite"]
    assert driver.post(
        "/v1/workspaces", json={"name": "Driver", "invite": invite}
    ).is_success
    assert (
        other.post(
            "/v1/workspaces", json={"name": "Other", "invite": invite}
        ).status_code
        == 404
    )
    driver_id = driver.get("/v1/workspaces").json()[0]["user"]
    command(admin, path, "vehicle", plate="AB23", kind="Van")
    vehicle = admin.get(path).json()["vehicles"][0]["id"]
    trip = command(
        admin,
        path,
        "shipment",
        reference="A1",
        driver=driver_id,
        vehicle=vehicle,
        origin="Origin",
        destination="Depot",
        eta="2027-03-01T10:00Z",
    )["id"]
    slot = {
        "shipment": trip,
        "warehouse": "North",
        "dock": "1",
        "version": "1",
        "start": "2027-03-01T10:00Z",
        "end": "2027-03-01T11:00Z",
    }
    command(admin, path, "book", **slot)
    slot["start"] = "2027-03-01T10:30Z"
    assert (
        admin.post(
            path + "/commands",
            json={"key": str(uuid4()), "action": "book", "fields": slot},
        ).status_code
        == 409
    )
    command(driver, path, "advance", shipment=trip, version="1")
    report = {
        "key": str(uuid4()),
        "action": "report",
        "fields": {
            "shipment": trip,
            "version": "2",
            "kind": "Delay",
            "minutes": "30",
            "note": "Rain",
        },
    }
    assert driver.post(path + "/commands", json=report).is_success
    assert driver.post(path + "/commands", json=report).json()["replayed"]
    (issue,) = admin.get(path).json()["issues"]
    assert (
        driver.post(
            path + "/commands",
            json={
                "key": str(uuid4()),
                "action": "resolve",
                "fields": {"issue": issue["id"]},
            },
        ).status_code
        == 403
    )
    command(admin, path, "acknowledge", issue=issue["id"])
    command(admin, path, "resolve", issue=issue["id"], resolution="Scheduled")
    command(
        driver, path, "advance", shipment=trip, version="2", recipient="Store manager"
    )
    assert driver.get(path).json()["shipments"][0]["state"] == "Delivered"
    command(admin, path, "revoke", member=driver_id)
    assert driver.get(path).status_code == 403


def test_receiving(accounts):
    admin = accounts("admin")
    path = (
        "/v1/workspaces/"
        + admin.post(
            "/v1/workspaces", json={"organization": "Fleet", "name": "Admin"}
        ).json()["id"]
    )
    command(
        admin,
        path,
        "order",
        supplier="Mill",
        warehouse="North",
        sku="A",
        quantity="10",
        paise="500",
    )
    order = admin.get(path).json()["orders"][0]["id"]
    command(admin, path, "receive", order=order)
    assert (
        admin.post(
            path + "/commands",
            json={"key": str(uuid4()), "action": "receive", "fields": {"order": order}},
        ).status_code
        == 409
    )
    command(
        admin, path, "adjust", warehouse="South", sku="A", quantity="3", reason="Count"
    )
    assert {
        s["warehouse"]: s["quantity"] for s in admin.get(path).json()["inventory"]
    } == {"NORTH": 10, "SOUTH": 3}


def test_worker_isolation(accounts):
    admin, driver, dispatcher = map(accounts, ["people", "road", "coord"])
    path = (
        "/v1/workspaces/"
        + admin.post(
            "/v1/workspaces", json={"organization": "Yard", "name": "Owner"}
        ).json()["id"]
    )
    details = {
        "name": "Test",
        "trade": "Operator",
        "shift": "Evening",
        "site": "Dock 2",
    }
    worker = command(admin, path, "worker", badge="OP5", **details)["id"]
    for role, client in [("driver", driver), ("dispatcher", dispatcher)]:
        code = command(admin, path, "invite", role=role)["invite"]
        assert client.post(
            "/v1/workspaces", json={"name": role, "invite": code}
        ).is_success
        assert (
            client.post(
                path + "/commands",
                json={
                    "action": "archive_worker",
                    "key": str(uuid4()),
                    "fields": {"worker": worker, "version": "1"},
                },
            ).status_code
            == 403
        )
    assert "workers" not in driver.get(path).json()
    assert dispatcher.get(path).json()["workers"][0]["trade"] == "Operator"
    command(
        admin,
        path,
        "edit_worker",
        worker=worker,
        version="1",
        **{**details, "site": "Dock 4"},
    )
    assert (
        admin.post(
            path + "/commands",
            json={
                "action": "archive_worker",
                "key": str(uuid4()),
                "fields": {"worker": worker, "version": "1"},
            },
        ).status_code
        == 409
    )
    command(admin, path, "archive_worker", worker=worker, version="2")
    assert admin.get(path).json()["workers"][0]["state"] == "Archived"
    command(admin, path, "restore_worker", worker=worker, version="3")
    assert admin.get(path).json()["workers"][0]["site"] == "Dock 4"
