"""Shared conversational presentation for Telegram and MAX."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .client import ApiError

TZ = timezone(timedelta(hours=7))
STATUS = {"pending":"На рассмотрении","approved":"Одобрена","rejected":"Отклонена","cancelled":"Отменена"}
MENU = [("/book","Подать заявку"),("/mine","Мои заявки"),("/schedule","Расписание"),
        ("/pending","Согласование"),("/report","Отчёт"),("/start","Главное меню")]


def local(value):
    return datetime.fromisoformat(value).astimezone(TZ).strftime("%d.%m.%Y %H:%M")


def interval(text):
    start, end = [datetime.strptime(s.strip(), "%d.%m.%Y %H:%M").replace(tzinfo=TZ)
                  for s in text.split("|")]
    return {"start_time":start.isoformat(),"end_time":end.isoformat()}


def lines(items):
    return "\n".join(f"{i}. {item['name']}" for i,item in enumerate(items,1)) or "Нет помещений."


def booking_line(b):
    return f"{b['id']} • {STATUS[b['status']]}\n{local(b['start_time'])} — {local(b['end_time'])}\n{b.get('description','')}"


class Dialog:
    def __init__(self, api):
        self.api = api
        self.states = {}

    def handle(self, uid, name, text):
        text = (text or "").strip()
        call = lambda action, **fields: self.api.action(uid, name, action, **fields)
        state = self.states.setdefault(uid,{})
        try:
            if text == "/start":
                actor = call("profile")["actor"]
                state.clear()
                choices = [label+" — "+cmd for cmd,label in MENU[:3]]
                if actor["role"] == "admin":
                    choices += [label+" — "+cmd for cmd,label in MENU[3:5]]
                    choices += ["/cancel_booking UUID — отмена после удаления события календаря"]
                return "СибКодинг\n" + "\n".join(choices)
            if text in ("/book","/schedule"):
                rooms = call("spaces")["items"]
                state.clear()
                state.update(step="room", mode=text, rooms=rooms)
                return "Выберите помещение, отправив номер:\n" + lines(rooms)
            if text == "/mine":
                items = call("mine")["items"]
                return "\n\n".join(booking_line(b) for b in items[:10]) or "У вас нет заявок."
            if text == "/pending":
                items = call("pending")["items"]
                state.clear()
                state.update(step="decision", bookings=items)
                if not items:
                    return "Нет заявок на согласование."
                return "Выберите номер заявки:\n"+"\n\n".join(str(i)+". "+booking_line(b) for i,b in enumerate(items[:10],1))
            if text == "/report":
                state.clear()
                state.update(step="report")
                return "Введите период (Красноярск): ДД.ММ.ГГГГ ЧЧ:ММ | ДД.ММ.ГГГГ ЧЧ:ММ"
            if text.startswith("/cancel_booking "):
                bid = text.split(maxsplit=1)[1]
                row = call("decide",booking_id=bid,status="cancelled")["booking"]
                return "Бронирование отменено: "+row["id"]
            if text.startswith("/"):
                return "Неизвестная команда. /start — главное меню."
            step = state.get("step")
            if step == "room":
                i = int(text)-1
                if not 0 <= i < len(state["rooms"]):
                    raise ValueError
                state.update(step="interval",space_id=state["rooms"][i]["id"])
                return "Введите начало и окончание (Красноярск):\nДД.ММ.ГГГГ ЧЧ:ММ | ДД.ММ.ГГГГ ЧЧ:ММ"
            if step == "interval":
                values = interval(text)
                if state["mode"] == "/schedule":
                    rows = call("schedule",space_id=state["space_id"],**values)["items"]
                    state.clear()
                    return "Подтверждённые интервалы в БД:\n"+("\n".join(local(r["start_time"])+" — "+local(r["end_time"]) for r in rows) or "Нет записей. Внешний календарь не проверен.")
                state.update(step="description",**values)
                return "Введите цель бронирования."
            if step == "description":
                state.update(step="confirm",description=text,request_id=str(uuid4()))
                return "Проверьте заявку:\n"+local(state["start_time"])+" — "+local(state["end_time"])+"\n"+text+"\nОтправьте «Да» для подачи или /start для отмены."
            if step == "confirm":
                if text.lower() != "да":
                    return "Введите «Да» или /start."
                b = call("submit",**{k:state[k] for k in ("space_id","start_time","end_time","description","request_id")})["booking"]
                state.clear()
                return "Заявка принята и передана ответственному: "+b["id"]
            if step == "decision":
                i=int(text)-1
                if not 0 <= i < min(10,len(state["bookings"])): raise ValueError
                state.update(step="status",booking_id=state["bookings"][i]["id"])
                return "Введите 1 — одобрить, 2 — отклонить."
            if step == "status":
                if text not in ("1","2"): raise ValueError
                state.update(step="reason",status="approved" if text=="1" else "rejected")
                return ("Создайте событие в Google Calendar и введите его ID." if text=="1" else "Введите причину отказа.")
            if step == "reason":
                field = "calendar_event_id" if state["status"]=="approved" else "reject_reason"
                b=call("decide",booking_id=state["booking_id"],status=state["status"],**{field:text})["booking"]
                state.clear()
                return "Решение сохранено: "+STATUS[b["status"]]
            if step == "report":
                rows=call("report",**interval(text))["items"]
                state.clear()
                counts={r["status"]:r["count"] for r in rows}
                return "Отчёт по помещению:\n"+"\n".join(label+": "+str(counts.get(k,0)) for k,label in STATUS.items())
            return "Введите /start для начала."
        except ApiError as exc:
            return str(exc)+"\nВведённые данные сохранены. Повторите действие или /start."
        except (ValueError, IndexError):
            return "Неверный формат или номер. Повторите ввод."
