CREATE TABLE quality_dispositions (
    cycle_id uuid PRIMARY KEY REFERENCES cycles(id),
    action text NOT NULL CHECK (action IN ('rework', 'scrap')),
    operator text NOT NULL CHECK (length(btrim(operator)) BETWEEN 1 AND 80),
    reason text NOT NULL CHECK (length(btrim(reason)) BETWEEN 1 AND 500),
    decided_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX cycles_quality_queue_idx ON cycles (finished_at, order_id, position)
    WHERE status IN ('rejected', 'review');
