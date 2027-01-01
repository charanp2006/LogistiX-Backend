# Company operations and workforce

## How a company starts

One person creates an account at /app?register and enters a display name and organization name. This creates a workspace and its first admin membership. The same account may create or join other workspaces. Use the workspace selector before acting. A workspace represents a company and its operations. It does not verify the company's legal registration.

1. Open **Team** and invite a dispatcher or driver. Send the code privately to the intended person. Each code works once and expires in 24 hours.
2. A teammate registers their own account or signs in, selects **Use an invitation code**, then joins. For an existing membership choose **Create or join** first.
3. Under **Workforce**, add workers such as laborers, loaders, crane operators and warehouse leads. A roster record is separate from a login. Use the worker's internal ID, name, trade, work site and current shift. Avoid identity documents, banking details and other sensitive fields.
4. Under **Fleet**, add vehicles. Under **Shipments**, pair a driver and vehicle with pickup, destination and ETA. Book a dock before delivery. An overlapping reservation at the same warehouse and dock is rejected.
5. The driver starts the trip and reports any delay. A dispatcher acknowledges it and records a resolution. The driver confirms the recipient at delivery. Check **Activity** and **Reports**.
6. Warehouse staff with appropriate dispatch access can enter purchases in **Orders**. Receiving a complete order adds stock once at its warehouse. Manual stock changes need a reason.

## Access matrix

| Capability | Admin | Dispatcher | Driver |
|---|---|---|---|
| Invite or revoke users | Yes | No | No |
| View crew roster | Yes | Yes | No |
| Create, edit, archive and restore workers | Yes | No | No |
| Create shipments and reserve docks | Yes | Yes | No |
| Update trip and report exception | All | All | Assigned trips |
| Resolve exception and receive stock | Yes | Yes | No |

A worker ID is unique within one organization. Edit changes the person's name, duty, site or shift. The original ID stays fixed. Archive retains the record and its ID. Restore before editing. Neither operation changes a login. Revoke a login separately in Team after reassigning active trips.

The current roster is a directory with one current shift label per worker. It has no payroll, clock-in, attendance calculations, document collection or automatic shift scheduling. Keep those decisions separate from dispatch access. Approved extensions should define consent, retention and the smallest necessary set of personal fields before adding them.

## HTTP contract

- GET /v1/workspaces returns active memberships.
- POST /v1/workspaces creates or joins using name plus exactly one of organization or invite.
- GET /v1/workspaces/{org} returns a scoped snapshot. Drivers do not receive the workers field. The roster is searchable in the client.
- POST /v1/workspaces/{org}/commands takes a UUID key, an action and a map of string fields. The server derives identity and membership from the authenticated session. A successful retry with the same key and body returns the prior receipt. A changed body with that key returns 409.

| Action | Required fields |
|---|---|
| worker | badge, name, trade, site, shift |
| edit_worker | worker, version, name, trade, site, shift |
| archive_worker | worker, version |
| restore_worker | worker, version |

Example request using fictional input

~~~json
{
  "key": "6342ed08-f6e2-4c89-b711-d904927da4da",
  "action": "worker",
  "fields": {
    "badge": "OP-17",
    "name": "Mira Das",
    "trade": "Crane operator",
    "site": "Berth 4",
    "shift": "06:00 to 14:00"
  }
}
~~~

On edits use the internal worker UUID from the snapshot, separate from the badge. Send the current version as a string. A stale version returns 409. Refetch and compare before resubmitting. Missing or invalid fields return 422. Forbidden access returns 403 and an inaccessible worker lookup returns 404. Each accepted change writes an activity event and increments the worker version in the same transaction.

## Deployment and rollback

Migration 0003_workers follows 0002. It creates workers, indexes org, enforces uniqueness on org and badge and enables RLS. Run migrations under the backend database owner. Do not grant the browser direct access. SQLite development databases get the new table on first connection after restarting the API. No worker data is seeded.

1. Back up the target and rehearse restoration in staging. Confirm the configured environment, database and Supabase project. Use the backend README for setup.
2. Run alembic upgrade head and alembic check. Start the updated API and verify its OpenAPI action list includes worker. Roll out the matching frontend.
3. Check an admin write, dispatcher read, driver exclusion and cross-company denial using disposable accounts. Test stale edits from two sessions.
4. If rollout fails, revert both application versions while preserving the new table. Downgrading below 0003 drops workforce records. Never use that as a routine rollback after customer data exists.

The backend test suite covers worker permissions, stale writes, archival and restoration. The PostgreSQL smoke test checks migrations and a tenant boundary with a substituted identity. It does not exercise hosted Supabase. The frontend browser workflow covers adding, editing, archiving and restoring a worker alongside the shipment flow.