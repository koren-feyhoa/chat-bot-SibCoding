ALTER TABLE bookings
    ADD CONSTRAINT valid_interval CHECK (end_time > start_time),
    ADD CONSTRAINT rejection_requires_reason CHECK
        (status <> 'rejected' OR NULLIF(btrim(reject_reason), '') IS NOT NULL),
    ADD CONSTRAINT approval_requires_event CHECK
        (status <> 'approved' OR NULLIF(btrim(calendar_event_id), '') IS NOT NULL),
    ADD CONSTRAINT approved_space_no_overlap EXCLUDE USING gist
        (space_key_range(space_id, space_id, '[]') WITH &&, tstzrange(start_time, end_time, '[)') WITH &&)
        WHERE (status = 'approved');
ALTER TABLE users ADD CONSTRAINT assigned_admin CHECK (role <> 'admin' OR space_id IS NOT NULL);
CREATE INDEX users_space_idx ON users(space_id);
CREATE INDEX bookings_user_idx ON bookings(user_id);
CREATE INDEX bookings_space_time_idx ON bookings(space_id, start_time);
CREATE INDEX admin_logs_admin_time_idx ON admin_logs(admin_id, created_at);
CREATE INDEX notifications_booking_idx ON booking_notifications(booking_id);

-- Создание заявки и текста уведомления выполняется одним вызовом.
CREATE FUNCTION create_booking_with_notification(
    client_id uuid, room_id uuid, starts timestamptz, ends timestamptz,
    purpose text, notification text
) RETURNS uuid LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE
    new_id uuid;
BEGIN
    INSERT INTO public.bookings(user_id, space_id, start_time, end_time, description)
        VALUES (client_id, room_id, starts, ends, purpose) RETURNING id INTO new_id;
    INSERT INTO public.booking_notifications(booking_id, message) VALUES (new_id, notification);
    RETURN new_id;
END;
$$;
