CREATE TABLE bench_events (
    device text NOT NULL,
    boot text NOT NULL,
    sequence bigint NOT NULL CHECK (sequence BETWEEN 1 AND 4294967295),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (device, boot, sequence)
);

CREATE TABLE mqtt_commands (
    id uuid PRIMARY KEY,
    expires_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('applied', 'unavailable', 'expired')),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
