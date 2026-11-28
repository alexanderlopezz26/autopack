CREATE TABLE recipes (
    id text PRIMARY KEY,
    parameters jsonb NOT NULL
);

CREATE TABLE orders (
    id uuid PRIMARY KEY,
    recipe_id text NOT NULL REFERENCES recipes(id),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'closed', 'aborted')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cycles (
    id uuid PRIMARY KEY,
    order_id uuid NOT NULL REFERENCES orders(id),
    position smallint NOT NULL CHECK (position BETWEEN 1 AND 100),
    color text NOT NULL CHECK (color IN ('rojo', 'azul', 'verde', 'sin_etiqueta')),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'completed', 'aborted', 'rejected', 'review')),
    started_at timestamptz,
    finished_at timestamptz,
    simulated_seconds double precision CHECK (simulated_seconds >= 0),
    inspection jsonb,
    inspection_source text CHECK (inspection_source IN ('synthetic_fixture', 'image_input')),
    UNIQUE (order_id, position),
    CHECK ((status = 'pending') = (started_at IS NULL)),
    CHECK ((status IN ('pending', 'running')) = (finished_at IS NULL))
);

CREATE TABLE cycle_events (
    cycle_id uuid NOT NULL REFERENCES cycles(id),
    sequence integer NOT NULL CHECK (sequence > 0),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    simulated_seconds double precision,
    state text NOT NULL,
    detail text NOT NULL,
    PRIMARY KEY (cycle_id, sequence)
);
