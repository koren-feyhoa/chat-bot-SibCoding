CREATE TYPE space_key_range AS RANGE (subtype = uuid);
CREATE TYPE messenger AS ENUM ('tg', 'max');
CREATE TYPE user_role AS ENUM ('client', 'admin');
CREATE TYPE booking_status AS ENUM ('pending', 'approved', 'rejected', 'cancelled');

CREATE TABLE spaces (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL,
    google_calendar_id text NOT NULL UNIQUE
);
CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    platform messenger NOT NULL,
    platform_user_id bigint NOT NULL,
    fullname text NOT NULL,
    role user_role NOT NULL DEFAULT 'client',
    space_id uuid REFERENCES spaces ON DELETE RESTRICT,
    UNIQUE (platform, platform_user_id)
);
CREATE TABLE bookings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users ON DELETE RESTRICT,
    space_id uuid NOT NULL REFERENCES spaces ON DELETE RESTRICT,
    start_time timestamptz NOT NULL,
    end_time timestamptz NOT NULL,
    description text NOT NULL,
    status booking_status NOT NULL DEFAULT 'pending',
    reject_reason text,
    calendar_event_id text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE admin_logs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id uuid NOT NULL REFERENCES users ON DELETE RESTRICT,
    action text NOT NULL,
    details text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE booking_notifications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id uuid NOT NULL REFERENCES bookings ON DELETE CASCADE,
    message text NOT NULL CHECK (btrim(message) <> ''),
    created_at timestamptz NOT NULL DEFAULT now()
);
