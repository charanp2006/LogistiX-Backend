import json
import secrets
import time
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update

from app.auth import DB, User, digest, require, router
from app.models import Membership, Organization
from app.tables import (
    bookings,
    events,
    invites,
    issues,
    loads,
    orders,
    profiles,
    stock,
    vehicles,
    workers,
)


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def uid():
    return str(uuid4())


class Join(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    organization: str = Field(default="", max_length=160)
    invite: str = Field(default="", max_length=128)


@router.post("/workspaces")
def join(body: Join, db: DB, user: User):
    require(
        bool(body.organization) != bool(body.invite),
        "Enter an organization or invitation.",
        422,
    )
    if body.invite:
        row = db.execute(
            select(invites)
            .where(
                invites.c.digest == digest(body.invite), invites.c.expires > time.time()
            )
            .with_for_update()
        ).first()
        require(row, "Invitation expired or invalid.", 404)
        org, role = row.org, row.role
        db.execute(delete(invites).where(invites.c.id == row.id))
    else:
        org, role = uuid4(), "admin"
        db.add(Organization(id=org, name=body.organization))
        db.flush()
    db.add(Membership(organization_id=org, user_id=user, role=role, active=True))
    db.execute(
        profiles.insert().values(id=uid(), org=org, user_id=user, name=body.name)
    )
    db.execute(
        events.insert().values(
            id=uid(),
            org=org,
            actor=str(user),
            time=now(),
            action="join",
            subject=str(user),
            message=f"{body.name} joined as {role}",
            digest="",
        )
    )
    return {"id": org}


@router.get("/workspaces")
def my_workspaces(db: DB, user: User):
    return [
        {"id": o.id, "name": o.name, "role": m.role, "user": user}
        for o, m in db.execute(
            select(Organization, Membership)
            .join(Membership, Membership.organization_id == Organization.id)
            .where(Membership.user_id == user, Membership.active)
        )
    ]


def authorize(db, user, org, lock=False):
    if lock:
        db.scalar(
            select(Organization.id).where(Organization.id == org).with_for_update()
        )
    m = db.get(Membership, (org, user))
    require(m and m.active, "Workspace access revoked.")
    return m.role


@router.get("/workspaces/{org}")
def snapshot(org: UUID, db: DB, user: User):
    role = authorize(db, user, org)
    driver = role == "driver"

    def rows(t, *conditions):
        return [
            {k: v for k, v in row.items() if k not in ("org", "digest")}
            for row in db.execute(
                select(t).where(t.c.org == org, *conditions)
            ).mappings()
        ]

    trips = rows(loads, loads.c.driver == str(user) if driver else True)
    ids = [s["id"] for s in trips]
    team = [
        {"id": p.user_id, "name": p.name, "active": m.active, "role": m.role}
        for p in db.execute(
            select(profiles).where(
                profiles.c.org == org, profiles.c.user_id == user if driver else True
            )
        )
        if (m := db.get(Membership, (org, p.user_id)))
    ]
    data = {
        "team": team,
        "shipments": trips,
        "vehicles": rows(
            vehicles,
            vehicles.c.id.in_([s["vehicle"] for s in trips]) if driver else True,
        ),
        "issues": rows(issues, issues.c.shipment.in_(ids) if driver else True),
        "events": sorted(
            rows(events, events.c.subject.in_(ids) if driver else True),
            key=lambda e: e["time"],
            reverse=True,
        ),
        "inventory": [],
        "orders": [],
        "bookings": rows(bookings, bookings.c.shipment.in_(ids) if driver else True),
    }
    if not driver:
        data.update(inventory=rows(stock), orders=rows(orders), workers=rows(workers))
    return data


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: UUID
    action: Literal[
        "invite",
        "revoke",
        "vehicle",
        "shipment",
        "assign",
        "advance",
        "report",
        "acknowledge",
        "resolve",
        "adjust",
        "order",
        "receive",
        "book",
        "cancel_booking",
        "worker",
        "edit_worker",
        "archive_worker",
        "restore_worker",
    ]
    fields: dict[str, str] = Field(max_length=20)


@router.post("/workspaces/{org}/commands")
def execute(org: UUID, body: Command, db: DB, user: User):
    role = authorize(db, user, org, True)
    actor = str(user)
    a = body.action
    key = str(body.key)
    signature = digest(json.dumps(body.model_dump(mode="json"), sort_keys=True))
    previous = db.execute(
        select(events).where(
            events.c.org == org, events.c.id == key, events.c.actor == actor
        )
    ).first()
    if previous:
        require(previous.digest == signature, "Request already used.", 409)
        return {"id": previous.subject, "replayed": True}
    if a in (
        "invite",
        "revoke",
        "worker",
        "edit_worker",
        "archive_worker",
        "restore_worker",
    ):
        require(role == "admin")
    elif a not in ("advance", "report"):
        require(role != "driver")

    def val(name):
        v = body.fields.get(name, "").strip()
        require(0 < len(v) <= 180, "Check " + name + ".", 422)
        return v

    def number(name, low=1):
        v = val(name)
        require(
            v.removeprefix("-").isdecimal() and low <= int(v) <= 100000000,
            "Invalid " + name + ".",
            422,
        )
        return int(v)

    def stamp(name):
        try:
            value = datetime.fromisoformat(val(name))
            require(value.tzinfo, "Timezone required.", 422)
            return value.astimezone(UTC).isoformat(timespec="seconds")
        except ValueError:
            require(False, "Invalid date.", 422)

    def find(t, k):
        row = db.execute(select(t).where(t.c.org == org, t.c.id == k)).first()
        require(row, "Record not found.", 404)
        return row

    def add(t, **values):
        db.execute(t.insert().values(id=uid(), org=org, **values))

    def change(t, k, **values):
        db.execute(update(t).where(t.c.org == org, t.c.id == k).values(**values))

    def member(k):
        try:
            m = db.get(Membership, (org, UUID(k)))
        except ValueError:
            m = None
        require(m and m.active, "Member unavailable.", 422)
        return m

    def adjust(warehouse, sku, delta):
        old = db.execute(
            select(stock).where(
                stock.c.org == org, stock.c.warehouse == warehouse, stock.c.sku == sku
            )
        ).first()
        qty = (old.quantity if old else 0) + delta
        require(delta and 0 <= qty <= 2000000000, "Check stock quantity.", 409)
        if old:
            change(stock, old.id, quantity=qty)
        else:
            add(stock, warehouse=warehouse, sku=sku, quantity=qty)

    def assignment():
        driver = val("driver")
        require(member(driver).role == "driver", "Select a driver.", 422)
        return driver, find(vehicles, val("vehicle")).id

    subject = uid()
    result = {}
    if a == "invite":
        r = val("role")
        require(r in ("driver", "dispatcher"), "Invalid role.", 422)
        token = secrets.token_urlsafe(24)
        add(invites, digest=digest(token), role=r, expires=int(time.time()) + 86400)
        result["invite"] = token
        message = f"Created a 24-hour {r} invitation"
    elif a == "revoke":
        subject = val("member")
        target = member(subject)
        require(target.role != "admin")
        require(
            not db.scalar(
                select(loads.c.id).where(
                    loads.c.org == org,
                    loads.c.driver == subject,
                    loads.c.state != "Delivered",
                )
            ),
            "Reassign open trips first.",
            409,
        )
        target.active = False
        message = "Revoked team access"
    elif a in ("worker", "edit_worker", "archive_worker", "restore_worker"):
        if a != "worker":
            subject = val("worker")
            worker = find(workers, subject)
            require(
                worker.version == number("version"),
                "Roster changed. Refresh before editing.",
                409,
            )
        if a in ("worker", "edit_worker"):
            values = {
                "name": val("name"),
                "trade": val("trade"),
                "site": val("site"),
                "shift": val("shift"),
            }
            if a == "worker":
                badge = val("badge").upper()
                db.execute(
                    workers.insert().values(
                        id=subject,
                        org=org,
                        badge=badge,
                        state="Active",
                        version=1,
                        **values,
                    )
                )
                message = f"Added worker {badge}"
            else:
                require(worker.state == "Active", "Restore this worker first.", 409)
                change(workers, subject, version=worker.version + 1, **values)
                message = f"Updated worker {worker.badge}"
        else:
            restoring = a == "restore_worker"
            require(
                worker.state == ("Archived" if restoring else "Active"),
                "Invalid status.",
                409,
            )
            change(
                workers,
                subject,
                version=worker.version + 1,
                state="Active" if restoring else "Archived",
            )
            message = ("Restored " if restoring else "Archived ") + worker.badge
    elif a == "vehicle":
        plate = val("plate").upper()
        add(vehicles, plate=plate, kind=val("kind"))
        message = "Added vehicle " + plate
    elif a == "shipment":
        driver, vehicle = assignment()
        ref = val("reference").upper()
        db.execute(
            loads.insert().values(
                id=subject,
                org=org,
                reference=ref,
                origin=val("origin"),
                destination=val("destination"),
                eta=stamp("eta"),
                state="Assigned",
                driver=driver,
                vehicle=vehicle,
                version=1,
            )
        )
        message = ref + " assigned"
    elif a in ("advance", "report", "assign", "book"):
        subject = val("shipment")
        trip = find(loads, subject)
        require(role != "driver" or trip.driver == actor)
        require(
            trip.version == number("version") and trip.state != "Delivered",
            "Trip changed. Refresh and review.",
            409,
        )
        if a == "advance":
            state = "In transit" if trip.state == "Assigned" else "Delivered"
            require(
                state != "Delivered"
                or not db.scalar(
                    select(issues.c.id).where(
                        issues.c.org == org,
                        issues.c.shipment == subject,
                        issues.c.state != "Resolved",
                    )
                ),
                "Resolve open issues before delivery.",
                409,
            )
            change(loads, subject, state=state, version=trip.version + 1)
            message = f"{trip.reference} · {state}"
            if state == "Delivered":
                message += " · Received by " + val("recipient")
        elif a == "assign":
            driver, vehicle = assignment()
            change(
                loads, subject, driver=driver, vehicle=vehicle, version=trip.version + 1
            )
            message = trip.reference + " reassigned"
        elif a == "report":
            add(
                issues,
                shipment=subject,
                kind=val("kind"),
                minutes=number("minutes", 0),
                note=val("note"),
                opened=now(),
                state="Open",
                resolution="",
            )
            message = trip.reference + " · " + val("kind") + " reported"
        else:
            start, end = stamp("start"), stamp("end")
            dock, wh = val("dock").upper(), val("warehouse").upper()
            require(start < end, "End must follow start.", 422)
            require(
                not db.scalar(
                    select(bookings.c.id).where(
                        bookings.c.org == org,
                        bookings.c.warehouse == wh,
                        bookings.c.dock == dock,
                        bookings.c.start < end,
                        bookings.c.end > start,
                    )
                ),
                "Dock already reserved.",
                409,
            )
            add(
                bookings,
                warehouse=wh,
                dock=dock,
                start=start,
                end=end,
                shipment=subject,
            )
            message = f"{trip.reference} booked at {wh} / {dock}"
    elif a == "cancel_booking":
        row = find(bookings, val("booking"))
        subject = row.shipment
        db.execute(
            delete(bookings).where(bookings.c.id == row.id, bookings.c.org == org)
        )
        message = "Cancelled booking at " + row.dock
    elif a in ("acknowledge", "resolve"):
        row = find(issues, val("issue"))
        subject = row.shipment
        require(
            row.state == ("Open" if a == "acknowledge" else "Acknowledged"),
            "Issue already changed.",
            409,
        )
        state = "Acknowledged" if a == "acknowledge" else "Resolved"
        change(
            issues,
            row.id,
            state=state,
            resolution=val("resolution") if a == "resolve" else "",
        )
        message = find(loads, subject).reference + " · " + row.kind + " · " + state
    elif a in ("adjust", "order"):
        wh, sku = val("warehouse").upper(), val("sku").upper()
        qty = number("quantity", -100000000 if a == "adjust" else 1)
        if a == "adjust":
            adjust(wh, sku, qty)
            message = f"{wh} · {sku} {qty:+} · {val('reason')}"
        else:
            add(
                orders,
                warehouse=wh,
                sku=sku,
                quantity=qty,
                paise=number("paise", 0),
                supplier=val("supplier"),
                state="Ordered",
            )
            message = f"Ordered {qty} × {sku} for {wh}"
    else:
        row = find(orders, val("order"))
        require(row.state == "Ordered", "Already received.", 409)
        adjust(row.warehouse, row.sku, row.quantity)
        change(orders, row.id, state="Received")
        message = f"Received {row.quantity} × {row.sku} at {row.warehouse}"
    db.execute(
        events.insert().values(
            id=key,
            org=org,
            actor=actor,
            time=now(),
            action=a,
            subject=subject,
            message=message[:500],
            digest=signature,
        )
    )
    return {"id": subject, **result}
