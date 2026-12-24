CREATE TABLE workflow (
    join_key       text PRIMARY KEY,
    plan_event_id  text,
    plan_revision  int,
    goal           text,
    status         text        NOT NULL DEFAULT 'AWAITING_PLAN',
    deadline       timestamptz,
    finalized      boolean     NOT NULL DEFAULT false,
    traceparent    text,
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX workflow_deadline ON workflow (deadline) WHERE NOT finalized;

-- Events are kept exactly as written, with the writer schema, so any run can be re-evaluated later.
CREATE TABLE review_inbox (
    seq           bigint GENERATED ALWAYS AS IDENTITY,
    source        text        NOT NULL,
    event_id      text        NOT NULL,
    join_key      text        NOT NULL,
    writer_schema text        NOT NULL,
    payload       bytea       NOT NULL,
    received_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, event_id)
);
CREATE INDEX review_inbox_join ON review_inbox (join_key, seq);

-- One row per plan and configuration: all three modes see identical input, which gives paired data.
CREATE TABLE verdict (
    plan_event_id    text        NOT NULL,
    mode             text        NOT NULL,
    join_key         text        NOT NULL,
    plan_revision    int         NOT NULL,
    outcome          text        NOT NULL,
    active           boolean     NOT NULL,
    reasons          text        NOT NULL,
    input_event_ids  text        NOT NULL,
    applied_adapters text        NOT NULL,
    evaluation_nanos bigint      NOT NULL,
    decided_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (plan_event_id, mode)
);
CREATE INDEX verdict_join ON verdict (join_key);

CREATE TABLE outbox (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic       text        NOT NULL,
    message_key text        NOT NULL,
    contract    text        NOT NULL,
    payload     bytea       NOT NULL,
    traceparent text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    sent_at     timestamptz
);
CREATE INDEX outbox_unsent ON outbox (id) WHERE sent_at IS NULL;
