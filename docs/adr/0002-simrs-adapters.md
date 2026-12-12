# ADR 0002: SIMRS adapters, outbox and contract test

- Status: accepted
- Date: 2026-12-12

## Context

Every clinic runs a different SIMRS, often written in PHP or Java by small teams. They must be able to connect it
in less than a day, and a SIMRS outage must never lose a notification.

## Decision

1. **One four-call interface** (`core/src/usgis/adapters/base.py`): pending orders, patient, images received,
   status update. Built-in: `none` (link mode), `rest`, `fhir`; or `module:Class` loaded from `adapters/`.
2. **The REST contract is the main path.** A SIMRS team implements four HTTP endpoints in its own language; no
   Python needed. `tools/mock_simrs/app.py` is the reference implementation.
3. **Transactional outbox.** Notifications are inserted in the same transaction as the change (link, cancel) and
   delivered by a separate `sync` service with exponential backoff (30 s to 1 h). Delivery is at-least-once, so the
   contract requires idempotent receivers.
4. **Pull, not push, for orders.** The sync worker polls `pending_orders()`; orders are matched on `external_id`,
   so repeated pulls create nothing. Every pulled order passes the same validation as one typed by staff.
5. **Contract test** (`python -m usgis contract-test`) runs the same checks against any adapter: ours in CI (REST
   against the mock, FHIR against HAPI), theirs against a staging SIMRS.

## Consequences

- Orders are picked up within `USGIS_SYNC_INTERVAL` (default 30 s), not instantly.
- An order cancelled in the SIMRS after it was pulled is not withdrawn here yet.
- `images_received` is sent once the first image of a study is linked; its instance count is the count at sending
  time, not necessarily the final one.
- FHIR is tested against HAPI only; national profiles (SATUSEHAT) are not.
