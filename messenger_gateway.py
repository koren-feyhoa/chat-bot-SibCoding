"""Trusted messenger gateway: identity and authorization remain on the API server."""
import hmac
import os
from datetime import datetime
from uuid import NAMESPACE_URL, uuid5

import psycopg
from flask import jsonify, request
from psycopg.rows import dict_row


def register(app, dsn, schemas, Problem, validate, serialize, check_booking, enqueue):
    @app.post("/messenger/<platform>/actions")
    def messenger_action(platform):
        setting = {"tg": "MESSENGER_TG_KEY", "max": "MESSENGER_MAX_KEY"}.get(platform)
        key = os.getenv(setting, "") if setting else ""
        other = os.getenv("MESSENGER_MAX_KEY" if platform == "tg" else "MESSENGER_TG_KEY", "")
        if not key or key in (other, os.getenv("API_ADMIN_KEY"), os.getenv("API_READ_KEY")) or not hmac.compare_digest(
            request.headers.get("X-Messenger-Key", "").encode(), key.encode()
        ):
            raise Problem(401, "Недействительный ключ платформы.")
        if not request.is_json:
            raise Problem(400, "Ожидается JSON.")
        data = request.get_json()
        validate(data, schemas["MessengerAction"])
        if any(isinstance(v, str) and "\x00" in v for v in data.values()):
            raise Problem(422, "Недопустимый символ.")
        action = data["action"]
        needed = {
            "submit": ("space_id", "request_id", "start_time", "end_time", "description"),
            "schedule": ("space_id", "start_time", "end_time"),
            "report": ("start_time", "end_time"),
            "decide": ("booking_id", "status"),
        }.get(action, ())
        if any(k not in data for k in needed):
            raise Problem(422, "Не заполнены обязательные поля действия.")
        for k in ("start_time", "end_time"):
            if k in data:
                data[k] = datetime.fromisoformat(data[k].replace("Z", "+00:00"))
        if "start_time" in data and "end_time" in data and data["end_time"] <= data["start_time"]:
            raise Problem(422, "Конец должен быть позже начала.")
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
            actor = conn.execute(
                """INSERT INTO users(platform,platform_user_id,fullname)
                   VALUES (%s,%s,%s) ON CONFLICT(platform,platform_user_id)
                   DO UPDATE SET fullname=excluded.fullname RETURNING *""",
                (platform, data["actor_id"], data["fullname"]),
            ).fetchone()
            aid = actor["id"]
            if action == "profile":
                return jsonify(actor=serialize(actor))
            if action == "spaces":
                rows = conn.execute("SELECT id,name FROM spaces ORDER BY name,id").fetchall()
            elif action == "mine":
                rows = conn.execute("SELECT * FROM bookings WHERE user_id=%s ORDER BY created_at DESC LIMIT 50", (aid,)).fetchall()
            elif action == "schedule":
                rows = conn.execute(
                    """SELECT start_time,end_time FROM bookings WHERE space_id=%s
                       AND status='approved' AND start_time<%s AND end_time>%s ORDER BY start_time""",
                    (data["space_id"], data["end_time"], data["start_time"]),
                ).fetchall()
            elif action == "submit":
                values = {k: data[k] for k in ("space_id","start_time","end_time","description")}
                values["user_id"] = aid
                check_booking(values, {})
                bid = uuid5(NAMESPACE_URL, f"sibcoding/messenger/{platform}/{aid}/{data['request_id']}")
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(bid),))
                old = conn.execute("SELECT * FROM bookings WHERE id=%s", (bid,)).fetchone()
                if old:
                    if any(str(old[k]) != str(v) and old[k] != v for k,v in values.items()):
                        raise Problem(409, "Ключ повтора уже использован для другой заявки.")
                    return jsonify(booking=serialize(old))
                if not conn.execute("SELECT 1 FROM spaces WHERE id=%s", (data["space_id"],)).fetchone():
                    raise Problem(404, "Помещение не найдено.")
                if conn.execute(
                    """SELECT 1 FROM bookings WHERE space_id=%s AND status='approved'
                       AND start_time<%s AND end_time>%s""",
                    (data["space_id"], data["end_time"], data["start_time"]),
                ).fetchone():
                    raise Problem(409, "Интервал уже занят.")
                row = conn.execute(
                    """INSERT INTO bookings(id,user_id,space_id,start_time,end_time,description)
                       VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                    (bid,aid,data["space_id"],data["start_time"],data["end_time"],data["description"]),
                ).fetchone()
                enqueue(conn,row,"Новая заявка","booking.created")
                return jsonify(booking=serialize(row))
            else:
                if actor["role"] != "admin":
                    raise Problem(403, "Действие доступно только назначенному администратору.")
                sid = actor["space_id"]
                if action == "pending":
                    rows = conn.execute(
                        """SELECT b.*,u.fullname FROM bookings b JOIN users u ON u.id=b.user_id
                           WHERE b.space_id=%s AND b.status='pending' ORDER BY b.created_at LIMIT 50""", (sid,)
                    ).fetchall()
                elif action == "report":
                    rows = conn.execute(
                        """SELECT status,count(*) AS count FROM bookings WHERE space_id=%s
                           AND created_at >= %s AND created_at < %s GROUP BY status ORDER BY status""",
                        (sid,data["start_time"],data["end_time"]),
                    ).fetchall()
                elif action == "decide":
                    old = conn.execute("SELECT * FROM bookings WHERE id=%s FOR UPDATE", (data["booking_id"],)).fetchone()
                    if not old or old["space_id"] != sid:
                        raise Problem(404, "Заявка не найдена в назначенном помещении.")
                    changes = {k:data[k] for k in ("status","calendar_event_id","reject_reason") if k in data}
                    check_booking(changes, old)
                    if old["status"] == changes["status"]:
                        return jsonify(booking=serialize(old))
                    row = conn.execute(
                        """UPDATE bookings SET status=%s,calendar_event_id=%s,reject_reason=%s
                           WHERE id=%s RETURNING *""",
                        (changes["status"], changes.get("calendar_event_id",old["calendar_event_id"]),
                         changes.get("reject_reason",old["reject_reason"]), old["id"]),
                    ).fetchone()
                    msg = {"approved":"Заявка одобрена","rejected":"Заявка отклонена: "+str(row["reject_reason"] or ""),
                           "cancelled":"Бронирование отменено"}[row["status"]]
                    enqueue(conn,row,msg[:500],"booking.status_changed")
                    conn.execute("INSERT INTO admin_logs(admin_id,action,details) VALUES (%s,%s,%s)",
                                 (aid,row["status"],str(row["id"])))
                    return jsonify(booking=serialize(row))
                else:
                    raise Problem(422,"Неизвестное действие.")
            return jsonify(items=[serialize(r) for r in rows])
