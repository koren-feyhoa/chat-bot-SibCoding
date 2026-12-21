"""One delivery pass. Run periodically; receiver deduplicates X-Event-ID."""
import hashlib
import hmac
import json
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def deliver(dsn, url=None, secret=None, routes=None):
    # Snapshot work, close the connection before external HTTP.
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        rows = conn.execute("""
            SELECT o.id AS event_id, o.event_type, n.booking_id, n.message,
                   u.platform,u.platform_user_id
            FROM webhook_outbox o
            JOIN booking_notifications n ON n.id=o.notification_id
            JOIN users u ON u.id=o.recipient_id
            WHERE o.delivered_at IS NULL ORDER BY n.created_at,o.id LIMIT 100
        """).fetchall()
    delivered = failed = 0
    for row in rows:
        if routes is not None:
            url, secret = routes.get(row["platform"], (None, None))
        if not url or not secret:
            failed += 1
            continue
        parsed = urlsplit(url)
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")):
            failed += 1
            continue
        event_id = str(row["event_id"])
        body = json.dumps(row, default=str, ensure_ascii=False).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        try:
            request = Request(url, data=body, headers={
                "Content-Type": "application/json",
                "X-Event-ID": event_id,
                "X-Signature": signature,
            }, method="POST")
            with build_opener(NoRedirect()).open(request, timeout=5) as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError("Webhook failed")
        except Exception:
            failed += 1
            continue
        with psycopg.connect(dsn) as conn:
            conn.execute("UPDATE webhook_outbox SET delivered_at=now() WHERE id=%s", (event_id,))
        delivered += 1
    return delivered, failed


if __name__ == "__main__":
    load_dotenv()
    routes = {p: (os.getenv("WEBHOOK_"+p.upper()+"_URL"), os.getenv("WEBHOOK_"+p.upper()+"_SECRET")) for p in ("tg","max")}
    ok, fail = deliver(os.environ["SIBCODING_DATABASE_URL"], routes=routes)
    print(f"Delivered: {ok}; failed: {fail}")
    raise SystemExit(bool(fail))
