-- Orders pulled from a SIMRS are matched on their external id, so pulling twice creates nothing new.
CREATE UNIQUE INDEX orders_external_id ON orders (external_id) WHERE external_id IS NOT NULL;

-- Notifications to the SIMRS, written in the same transaction as the change they report.
-- The sync worker delivers them and retries with backoff, so a SIMRS outage loses nothing.
CREATE TABLE outbox (
    id                  bigserial PRIMARY KEY,
    kind                text NOT NULL CHECK (kind IN ('images_received', 'status')),
    order_id            bigint NOT NULL REFERENCES orders (id),
    study_instance_uid  text REFERENCES study (study_instance_uid),
    status              text,
    attempts            integer NOT NULL DEFAULT 0,
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    last_error          text,
    done_at             timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX outbox_due ON outbox (next_attempt_at) WHERE done_at IS NULL;
