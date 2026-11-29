ALTER TABLE quality_reinspections
    ADD CONSTRAINT quality_reinspection_decision_key UNIQUE (id, decision);

CREATE TABLE quality_releases (
    reinspection_id bigint PRIMARY KEY,
    evidence_decision text GENERATED ALWAYS AS ('accept'::text) STORED,
    approver text NOT NULL CHECK (length(btrim(approver)) BETWEEN 1 AND 80),
    reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 500),
    released_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (reinspection_id, evidence_decision)
        REFERENCES quality_reinspections (id, decision)
);
