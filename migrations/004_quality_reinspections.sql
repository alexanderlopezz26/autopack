CREATE TABLE quality_reinspections (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cycle_id uuid NOT NULL REFERENCES quality_dispositions(cycle_id),
    image_sha256 text NOT NULL CHECK (image_sha256 ~ '^[0-9a-f]{64}$'),
    operator text NOT NULL CHECK (length(btrim(operator)) BETWEEN 1 AND 80),
    inspection jsonb NOT NULL,
    decision text GENERATED ALWAYS AS (inspection->>'decision') STORED NOT NULL
        CHECK (decision IN ('accept', 'reject', 'review')),
    checked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (cycle_id, image_sha256)
);

CREATE UNIQUE INDEX quality_one_verified_rework_idx ON quality_reinspections (cycle_id)
    WHERE decision = 'accept';
CREATE INDEX quality_cycle_reinspections_idx ON quality_reinspections (cycle_id, id DESC);
