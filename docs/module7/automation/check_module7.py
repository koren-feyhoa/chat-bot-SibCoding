"""Cross-messenger integration with actual HTTP and disposable PostgreSQL."""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
import api
import psycopg
from werkzeug.serving import make_server
from dispatch_webhooks import deliver
from src.client import Gateway
from src.dialog import Dialog
from src.webhook_receiver import create_app

def check(name, condition):
    assert condition,name
    print("PASS:",name,flush=True)

def server(app):
    srv=make_server("127.0.0.1",0,app,threaded=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv,f"http://127.0.0.1:{srv.server_port}"

def count(table):
    assert table in ("bookings","booking_notifications","webhook_outbox","admin_logs")
    with psycopg.connect(api.dsn) as c:
        return c.execute("SELECT count(*) FROM "+table).fetchone()[0]

api_server,url=server(api.app)
tg=Gateway("tg",url,os.environ["MESSENGER_TG_KEY"])
mx=Gateway("max",url,os.environ["MESSENGER_MAX_KEY"])
a=api.app.test_client()
room="00000000-0000-0000-0000-000000000001"
other="00000000-0000-0000-0000-000000000002"
max_headers={"X-Messenger-Key":os.environ["MESSENGER_MAX_KEY"]}
def action(platform,headers,**data):
    return a.post("/messenger/"+platform+"/actions",headers=headers,json=data)
check("No admin panel",a.get("/interface/").status_code==404)
check("Legacy API requires key",a.get("/bookings").status_code==401)
check("MAX key cannot act as Telegram",action("tg",max_headers,actor_id=102,fullname="Test",action="profile").status_code==401)
check("Telegram admin preserved",tg.action(102,"Администратор","profile")["actor"]["role"]=="admin")
check("Same numeric ID on MAX is separate client",mx.action(102,"MAX клиент","profile")["actor"]["role"]=="client")
check("Client cannot list approval queue",action("max",max_headers,actor_id=102,fullname="MAX",action="pending").status_code==403)
before=tuple(count(x) for x in ("bookings","booking_notifications","webhook_outbox"))
data=dict(space_id=room,request_id=str(uuid4()),start_time="2027-01-18T10:00:00+07:00",end_time="2027-01-18T11:00:00+07:00",description="MAX cross-platform test")
b=mx.action(102,"MAX клиент","submit",**data)["booking"]
check("MAX submits through HTTP",b["status"]=="pending")
check("Same request returns same booking",mx.action(102,"MAX клиент","submit",**data)["booking"]["id"]==b["id"])
check("One booking, notification, outbox event",tuple(count(x) for x in ("bookings","booking_notifications","webhook_outbox"))==tuple(v+1 for v in before))
check("Telegram admin sees MAX booking",any(r["id"]==b["id"] for r in tg.action(102,"Администратор","pending")["items"]))
check("Telegram client cannot see MAX private booking",not any(r["id"]==b["id"] for r in tg.action(101,"TG клиент","mine")["items"]))
check("MAX client cannot decide",action("max",max_headers,actor_id=102,fullname="MAX",action="decide",booking_id=b["id"],status="rejected",reject_reason="x").status_code==403)
# Provision test-only second admin by database fixture (not bot).
with psycopg.connect(api.dsn) as c:
    c.execute("UPDATE users SET role='admin',space_id=%s WHERE platform='max' AND platform_user_id=102",(other,))
check("Admin cannot decide in other room",action("max",max_headers,actor_id=102,fullname="MAX",action="decide",booking_id=b["id"],status="rejected",reject_reason="x").status_code==404)
with psycopg.connect(api.dsn) as c:
    c.execute("UPDATE users SET role='client',space_id=NULL WHERE platform='max' AND platform_user_id=102")
check("Rejection without reason yields RFC9457", (r:=action("tg",{"X-Messenger-Key":os.environ["MESSENGER_TG_KEY"]},actor_id=102,fullname="Администратор",action="decide",booking_id=b["id"],status="rejected")).status_code==422 and r.content_type=="application/problem+json" and count("webhook_outbox")==before[2]+1)
check("Telegram admin rejects MAX booking",tg.action(102,"Администратор","decide",booking_id=b["id"],status="rejected",reject_reason="Учебный отказ")["booking"]["status"]=="rejected")
check("Repeat decision does not duplicate notification",tg.action(102,"Администратор","decide",booking_id=b["id"],status="rejected",reject_reason="Учебный отказ")["booking"]["status"]=="rejected" and count("webhook_outbox")==before[2]+2)
check("MAX sees own changed status",mx.action(102,"MAX клиент","mine")["items"][0]["status"]=="rejected")
check("Report uses assigned room",any(r["status"]=="rejected" for r in tg.action(102,"Администратор","report",start_time="2020-01-01T00:00:00Z",end_time="2035-01-01T00:00:00Z")["items"]))
sent={}
with tempfile.TemporaryDirectory() as d:
    routes={}; servers=[]
    for p in ("tg","max"):
        secret="test-"+p
        receiver=create_app(p,secret,str(Path(d)/f"{p}.sqlite3"),lambda uid,msg,p=p:sent.setdefault(p,[]).append((uid,msg)))
        srv,base=server(receiver);servers.append(srv);routes[p]=(base+"/events",secret)
    try:
        check("Signed webhook delivered via correct independent receivers",deliver(api.dsn,routes=routes)==(2,0) and set(sent)=={"tg","max"})
        check("Notify assigned Telegram admin and original MAX client",sent["tg"][0][0]==102 and sent["max"][0][0]==102 and "отклонена" in sent["max"][0][1])
        check("No repeated delivery after acknowledgment",deliver(api.dsn,routes=routes)==(0,0))
    finally:
        for srv in servers:srv.shutdown()
dialog=Dialog(tg)
check("Telegram conversation menu","Подать заявку" in dialog.handle(101,"TG клиент","/start"))
dialog.handle(101,"TG клиент","/book")
check("Selection and retry on malformed input","Неверный" in dialog.handle(101,"TG клиент","99"))
dialog.handle(101,"TG клиент","1")
dialog.handle(101,"TG клиент","19.01.2027 10:00 | 19.01.2027 11:00")
dialog.handle(101,"TG клиент","Проверка диалога")
check("Telegram conversation submits","Заявка принята" in dialog.handle(101,"TG клиент","Да"))
check("MAX conversation menu", "Мои заявки" in Dialog(mx).handle(102,"MAX клиент","/start"))
from src.max_bot import create_app as max_app
max_replies=[]
mx_in=max_app(Dialog(mx),"test-incoming",lambda uid,msg:max_replies.append((uid,msg))).test_client()
update={"update_type":"message_created","message":{"sender":{"user_id":102,"first_name":"MAX"},"recipient":{"chat_type":"dialog"},"body":{"text":"/start"}}}
check("MAX incoming webhook rejects missing secret",mx_in.post("/max/update",json=update).status_code==401)
check("MAX incoming webhook extracts trusted user",mx_in.post("/max/update",json=update,headers={"X-Max-Bot-Api-Secret":"test-incoming"}).status_code==200 and max_replies[0][0]==102 and "Мои заявки" in max_replies[0][1])
api_server.shutdown()
print("ALL CHECKS PASSED")
