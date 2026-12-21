"""Thin HTTP client; server decides identity, permissions and booking state."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ApiError(Exception):
    pass


class Gateway:
    def __init__(self, platform, base=None, key=None):
        self.platform = platform
        self.base = (base or os.environ["SIBCODING_API_URL"]).rstrip("/")
        self.key = key or os.environ["MESSENGER_" + platform.upper() + "_KEY"]
        url = urlsplit(self.base)
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost")):
            raise ValueError("Удалённый API должен использовать HTTPS.")

    def action(self, user_id, fullname, action, **fields):
        data = dict(actor_id=user_id, fullname=fullname, action=action, **fields)
        req = Request(self.base + "/messenger/" + self.platform + "/actions",
                      data=json.dumps(data).encode(), headers={"X-Messenger-Key": self.key,
                      "Content-Type": "application/json"}, method="POST")
        try:
            with build_opener(NoRedirect()).open(req, timeout=10) as res:
                return json.load(res)
        except HTTPError as exc:
            try:
                detail = json.load(exc).get("detail", "Ошибка запроса.")
            except (ValueError, AttributeError):
                detail = "Ошибка запроса."
            prefix = "Нет прав. " if exc.code == 403 else "Ошибка сервиса. " if exc.code >= 500 else ""
            detail = detail.replace("is a required property", "— обязательное поле").replace("is not a", "— неверный формат").replace("is too long", "— слишком длинное значение")
            raise ApiError(prefix + detail) from None
        except (URLError, TimeoutError, ValueError):
            raise ApiError("Сервис временно недоступен. Повторите действие.") from None
