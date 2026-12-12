CREATE TABLE patient (
    id          bigserial PRIMARY KEY,
    mrn         text NOT NULL UNIQUE,
    name        text NOT NULL,
    birth_date  date,
    sex         text CHECK (sex IN ('M', 'F', 'O')),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE orders (
    id                     bigserial PRIMARY KEY,
    accession_number       text NOT NULL UNIQUE,
    patient_id             bigint NOT NULL REFERENCES patient (id),
    procedure_description  text NOT NULL,
    station_aet            text,
    scheduled_at           timestamptz NOT NULL,
    status                 text NOT NULL DEFAULT 'scheduled'
                           CHECK (status IN ('scheduled', 'images_received', 'completed', 'cancelled')),
    study_instance_uid     text NOT NULL UNIQUE,
    external_id            text,
    created_at             timestamptz NOT NULL DEFAULT now(),
    updated_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE study (
    study_instance_uid   text PRIMARY KEY,
    orthanc_id           text NOT NULL,
    order_id             bigint REFERENCES orders (id),
    link_status          text NOT NULL CHECK (link_status IN ('auto', 'manual', 'pending')),
    pending_reason       text,
    dicom_patient_id     text,
    dicom_patient_name   text,
    dicom_accession      text,
    received_at          timestamptz NOT NULL DEFAULT now(),
    CHECK ((link_status = 'pending') = (order_id IS NULL))
);
CREATE INDEX study_pending ON study (received_at) WHERE link_status = 'pending';

-- SOP Instance UID is the unique key: a resent image is a no-op.
CREATE TABLE instance (
    sop_instance_uid     text PRIMARY KEY,
    study_instance_uid   text NOT NULL REFERENCES study (study_instance_uid),
    series_instance_uid  text NOT NULL,
    orthanc_id           text NOT NULL,
    sha256               char(64) NOT NULL,
    size_bytes           bigint NOT NULL,
    received_at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
    id              bigserial PRIMARY KEY,
    username        text NOT NULL UNIQUE,
    password_hash   text NOT NULL,
    role            text NOT NULL CHECK (role IN ('admin', 'operator', 'doctor')),
    active          boolean NOT NULL DEFAULT true,
    failed_logins   integer NOT NULL DEFAULT 0,
    locked_until    timestamptz
);

CREATE TABLE session (
    token_hash  char(64) PRIMARY KEY,
    user_id     bigint NOT NULL REFERENCES users (id),
    expires_at  timestamptz NOT NULL
);

-- Tamper-evident: rows can only be added; each row hashes the previous one (see audit.py).
CREATE TABLE audit_log (
    seq        bigserial PRIMARY KEY,
    ts         timestamptz NOT NULL DEFAULT now(),
    actor      text NOT NULL,
    action     text NOT NULL,
    entity     text NOT NULL,
    entity_id  text NOT NULL,
    record     text NOT NULL,
    prev_hash  char(64) NOT NULL,
    hash       char(64) NOT NULL UNIQUE
);

CREATE FUNCTION audit_log_readonly() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END $$;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_readonly();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_readonly();

CREATE TABLE ingest_cursor (
    id   integer PRIMARY KEY CHECK (id = 1),
    seq  bigint NOT NULL
);
INSERT INTO ingest_cursor VALUES (1, 0);
