"""Integration suite on an already migrated disposable database."""
import hashlib
import hmac
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import api
from dispatch_webhooks import deliver
import psycopg

a = api.app.test_client()
admin = {"X-API-Key": os.environ["API_ADMIN_KEY"]}
reader = {"X-API-Key": os.environ["API_READ_KEY"]}
room = "00000000-0000-0000-0000-000000000001"
client = "00000000-0000-0000-0000-000000000003"
payload = dict(space_id=room, user_id=client, description="Module 7 integration",
               start_time="2027-01-15T10:00:00+07:00", end_time="2027-01-15T11:00:00+07:00")
headers = {**admin, "Idempotency-Key": str(uuid4())}
def check(name, cond):
    assert cond, name
    print("PASS:", name, flush=True)

def count(table):
    assert table in ("bookings","booking_notifications","webhook_outbox")
    with psycopg.connect(api.dsn) as c:
        return c.execute("SELECT count(*) FROM "+table).fetchone()[0]

check("Interface HTML", a.get("/interface/").status_code == 200)
check("No key -> 401", a.get("/bookings").status_code == 401)
check("Read key cannot create -> 403", a.post("/bookings", json=payload, headers={**reader,"Idempotency-Key":str(uuid4())}).status_code==403)
before=tuple(count(x) for x in ("bookings","booking_notifications","webhook_outbox"))
r=a.post("/bookings", json=payload, headers=headers)
check("Booking create -> 201", r.status_code==201)
bid=r.json["id"]
check("Same idempotency key -> same ID",a.post("/bookings",json=payload,headers=headers).json["id"]==bid)
check("Exactly one booking, notification, routed webhook",tuple(count(x) for x in ("bookings","booking_notifications","webhook_outbox"))==tuple(x+1 for x in before))
with psycopg.connect(api.dsn) as c:
    check("Recipient assigned to room",c.execute("SELECT recipient_id::text FROM webhook_outbox WHERE event_type='booking.created'").fetchone()[0]=="00000000-0000-0000-0000-000000000004")
bad=a.patch("/bookings/"+bid,json={"status":"rejected"},headers=admin)
check("Refusal RFC 9457, no side effects",bad.status_code==422 and bad.content_type=="application/problem+json" and "detail" in bad.json and count("webhook_outbox")==before[2]+1)
r=a.patch("/bookings/"+bid,json={"status":"approved","calendar_event_id":"fixture-event-1"},headers=admin)
check("Approval via contract, fixture calendar ID",r.status_code==200 and r.json["status"]=="approved")
check("Status notification persisted",len(a.get("/notifications?booking_id="+bid,headers=reader).json)==2)
check("Repeat approval does not duplicate notification",a.patch("/bookings/"+bid,json={"status":"approved","calendar_event_id":"fixture-event-1"},headers=admin).status_code==200 and count("webhook_outbox")==before[2]+2)
events={}
secret="local-test-secret"
class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        body=self.rfile.read(int(self.headers["Content-Length"]))
        assert hmac.compare_digest(self.headers["X-Signature"],hmac.new(secret.encode(),body,hashlib.sha256).hexdigest())
        event=json.loads(body)
        events[self.headers["X-Event-ID"]]=event
        self.send_response(204);self.end_headers()
    def log_message(self,*args): pass
server=ThreadingHTTPServer(("127.0.0.1",0),Receiver)
threading.Thread(target=server.serve_forever,daemon=True).start()
try:
    url=f"http://127.0.0.1:{server.server_port}/events"
    check("Webhook received after commit (signed)",deliver(api.dsn,url,secret)==(2,0) and len(events)==2)
    check("Approval recipient is booking author",any(e["event_type"]=="booking.status_changed" and e["platform_user_id"]==101 for e in events.values()))
    check("No duplicate after acknowledged delivery",deliver(api.dsn,url,secret)==(0,0))
finally:
    server.shutdown();server.server_close()
check("Report uses approved filter",any(b["id"]==bid for b in a.get("/bookings?status=approved",headers=reader).json))
print("ALL CHECKS PASSED")
