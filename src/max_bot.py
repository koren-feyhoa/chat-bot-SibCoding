"""MAX adapter using official HTTPS Bot API and authenticated incoming webhook."""
import hmac
import json
import os
from urllib.request import Request, build_opener, HTTPRedirectHandler

from dotenv import load_dotenv
from flask import Flask, request
from .client import Gateway
from .dialog import Dialog


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def send_max(uid, text):
    req=Request(f"https://platform-api2.max.ru/messages?user_id={int(uid)}",
                data=json.dumps({"text":text,"notify":True}).encode(),
                headers={"Authorization":os.environ["MAX_BOT_TOKEN"],"Content-Type":"application/json"},
                method="POST")
    with build_opener(NoRedirect()).open(req, timeout=10) as result:
        body=json.load(result)
        if "message" not in body:
            raise RuntimeError("MAX did not acknowledge the message")


def extract(update):
    event=update.get("update_type")
    if event=="bot_started":
        user=update.get("user",{})
        text="/start"
    elif event=="message_created":
        message=update.get("message",{})
        if message.get("recipient",{}).get("chat_type")!="dialog":
            return None
        user=message.get("sender",{})
        text=message.get("body",{}).get("text")
    else:
        return None
    if not text or user.get("is_bot") or type(user.get("user_id")) is not int:
        return None
    name=" ".join(x for x in (user.get("first_name"),user.get("last_name")) if x) or "Пользователь"
    return user["user_id"],name,text


def create_app(dialog, secret, send=send_max):
    if not secret:
        raise ValueError("MAX_INCOMING_SECRET required")
    app=Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"]=1024*1024
    @app.post("/max/update")
    def update():
        if not hmac.compare_digest(request.headers.get("X-Max-Bot-Api-Secret","").encode(),secret.encode()):
            return "",401
        if not request.is_json:
            return "",400
        raw=request.get_json()
        if not isinstance(raw,dict):
            return "",422
        event=extract(raw)
        if event:
            uid,name,text=event
            reply=dialog.handle(uid,name,text)
            send(uid,reply)
        return "",200
    return app

def main():
    load_dotenv()
    app=create_app(Dialog(Gateway("max")),os.environ["MAX_INCOMING_SECRET"])
    # Local only; expose /max/update through a production HTTPS reverse proxy.
    app.run(host="127.0.0.1",port=int(os.getenv("MAX_INCOMING_PORT","8767")))

if __name__=="__main__":
    main()
