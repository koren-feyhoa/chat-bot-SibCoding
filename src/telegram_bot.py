"""Telegram worker for a separate server. No database or calendar credentials."""
import asyncio
import os
from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CallbackQueryHandler, MessageHandler, filters
from .client import Gateway
from .dialog import Dialog, MENU

def main():
    load_dotenv()
    dialog = Dialog(Gateway("tg"))
    async def handle(update, context):
        if not update.effective_user or update.effective_chat.type != "private":
            return
        if update.callback_query:
            await update.callback_query.answer()
            text=update.callback_query.data
        else:
            text=update.effective_message.text
        user=update.effective_user
        reply=await asyncio.to_thread(dialog.handle,user.id,user.full_name,text)
        buttons=InlineKeyboardMarkup([[InlineKeyboardButton(label,callback_data=cmd)] for cmd,label in MENU[:3]]) if text=="/start" else None
        await update.effective_message.reply_text(reply,reply_markup=buttons)
    app=Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).build()
    app.add_handler(MessageHandler(filters.TEXT,handle))
    app.add_handler(CallbackQueryHandler(handle))
    app.run_polling()

if __name__=="__main__":
    main()
