-- Module 7: atomic event registration; delivery is outside a DB transaction.
CREATE TABLE webhook_outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    notification_id uuid NOT NULL REFERENCES booking_notifications(id) ON DELETE CASCADE,
    recipient_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    event_type text NOT NULL CHECK (event_type IN ('booking.created','booking.status_changed')),
    delivered_at timestamptz,
    UNIQUE (notification_id, recipient_id)
);
CREATE INDEX webhook_outbox_pending_idx ON webhook_outbox(id) WHERE delivered_at IS NULL;
CREATE INDEX webhook_outbox_recipient_idx ON webhook_outbox(recipient_id);
