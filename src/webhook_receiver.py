"""One private signed webhook endpoint per messenger worker."""
import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
from uuid import UUID

from dotenv import load_dotenv
from flask import Flask, request


def create_app(platform, secret, receipt_file, send):
    if not secret:
        raise ValueError("Webhook secret required")
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16384
    with sqlite3.connect(receipt_file) as db:
        db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY)")
    @app.post("/events")
    def events():
        raw = request.get_data()
        expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, request.headers.get("X-Signature", "")):
            return "", 401
        try:
            event=json.loads(raw)
            eid=str(UUID(event["event_id"]))
            if eid != request.headers.get("X-Event-ID") or event["platform"] != platform:
                return "", 403
            if type(event["platform_user_id"]) is not int or event["platform_user_id"] <= 0:
                return "", 422
            message=event["message"]+"\nЗаявка: "+str(UUID(event["booking_id"]))
        except (ValueError, KeyError, TypeError):
            return "", 422
        # Local serialized receipt; if process dies after send, retry may duplicate.
        with sqlite3.connect(receipt_file,timeout=15) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM receipts WHERE id=?",(eid,)).fetchone():
                return "",204
            try:
                send(event["platform_user_id"],message)
            except Exception:
                db.rollback()
                return "",503
            db.execute("INSERT INTO receipts(id) VALUES (?)",(eid,))
        return "",204
    return app


def main():
    load_dotenv()
    platform=os.environ["BOT_PLATFORM"]
    if platform=="tg":
        from telegram import Bot
        async def send_async(uid,msg):
            async with Bot(os.environ["TELEGRAM_BOT_TOKEN"]) as bot:
                await bot.send_message(chat_id=uid,text=msg)
    elif platform=="max":
        from .max_bot import send_max
        async def send_async(uid,msg):
            await asyncio.to_thread(send_max,uid,msg)
    else:
        raise ValueError("BOT_PLATFORM must be tg or max")
    app=create_app(platform,os.environ["WEBHOOK_"+platform.upper()+"_SECRET"],
                   os.environ.get("WEBHOOK_RECEIPTS","webhook-"+platform+".sqlite3"),
                   lambda uid,msg:asyncio.run(send_async(uid,msg)))
    app.run(host="127.0.0.1",port=int(os.getenv("WEBHOOK_PORT","8765")))

if __name__=="__main__":
    main()
