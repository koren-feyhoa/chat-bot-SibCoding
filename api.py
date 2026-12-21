"""REST interface for the SibCoding booking database."""

import hmac
import os
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
import yaml
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_file, send_from_directory
from jsonschema import Draft4Validator, FormatChecker
from psycopg import sql
from psycopg.rows import dict_row
from werkzeug.exceptions import BadRequest, HTTPException

load_dotenv()
app = Flask(__name__)
root = Path(__file__).parent
contract = root / "docs/api/openapi.yaml"
spec = yaml.safe_load(contract.read_text("utf8"))
schemas = spec["components"]["schemas"]
tables = {
    "spaces": "spaces",
    "users": "users",
    "bookings": "bookings",
    "notifications": "booking_notifications",
    "admin-logs": "admin_logs",
}
keys = [os.environ["API_ADMIN_KEY"], os.environ["API_READ_KEY"]]
if not all(k.strip() for k in keys) or keys[0] == keys[1]:
    raise RuntimeError("Two distinct API keys are required")
dsn = os.environ["SIBCODING_DATABASE_URL"]
formats = FormatChecker()
# OpenAPI 3.0 nullable fields are unions in JSON Schema.
for model in schemas.values():
    for field in model.get("properties", {}).values():
        if field.get("nullable"):
            field["type"] = [field["type"], "null"]


class Problem(Exception):
    def __init__(self, status, detail):
        self.status = status
        self.detail = detail


@app.errorhandler(Exception)
def handle_error(exc):
    if isinstance(exc, Problem):
        code, detail = exc.status, exc.detail
    elif isinstance(exc, HTTPException):
        code, detail = exc.code, exc.description
    elif isinstance(exc, psycopg.IntegrityError):
        code, detail = 409, "Запись уже существует, связана с другими данными или интервал занят."
        if exc.sqlstate in ("23514", "23502"):
            code, detail = 422, "Проверьте обязательные поля, назначение администратора и интервал."
    elif isinstance(exc, psycopg.DataError):
        code, detail = 422, "Значение вне допустимого диапазона."
    else:
        app.logger.exception("API failure")
        code, detail = 500, "Не удалось обработать запрос."
    title = spec["components"]["responses"].get(f"E{code}", {}).get("description", "Ошибка HTTP")
    response = jsonify(type=f"urn:sibcoding:http:{code}", title=title, status=code, detail=detail)
    response.status_code = code
    response.content_type = "application/problem+json"
    if code == 401:
        response.headers["WWW-Authenticate"] = "ApiKey"
    return response


@app.get("/openapi.yaml")
def specification():
    return send_file(contract)


@app.get("/docs")
def docs():
    return """<!doctype html><meta charset=utf-8><title>СибКодинг API</title>
    <link rel=stylesheet href="/ui/swagger-ui.css"><div id="swagger"></div>
    <script src="/ui/swagger-ui-bundle.js"></script>
    <script>SwaggerUIBundle({url:'/openapi.yaml',dom_id:'#swagger',docExpansion:'list'})</script>"""


@app.get("/ui/<asset>")
def assets(asset):
    if asset not in ("swagger-ui.css", "swagger-ui-bundle.js"):
        raise Problem(404, "Файл отсутствует")
    return send_from_directory(
        os.getenv("SWAGGER_DIST", root / "node_modules/swagger-ui-dist"), asset
    )


def authenticate(method):
    supplied = request.headers.get("X-API-Key", "").encode()
    admin, reader = [hmac.compare_digest(supplied, k.encode()) for k in keys]
    if not (admin or reader):
        raise Problem(401, "Передайте действующий ключ в X-API-Key.")
    if not admin and method != "get":
        raise Problem(403, "Для изменения данных нужен ключ администратора.")


def validate(value, schema):
    error = next(Draft4Validator(schema, format_checker=formats).iter_errors(value), None)
    if error:
        raise Problem(422, f"{error.json_path}: {error.message[:180]}")


def parse(op, identifier):
    params = {}
    for param in op["parameters"]:
        name = param["name"]
        schema = param["schema"]
        if param["in"] == "query":
            value = request.args.get(name, schema.get("default"))
            if len(request.args.getlist(name)) > 1:
                raise Problem(422, "Параметр указан дважды.")
            if value is None:
                continue
            if schema["type"] == "integer":
                try:
                    value = int(value)
                except ValueError:
                    raise Problem(422, f"{name} должен быть целым.")
        elif param["in"] == "header":
            value = request.headers.get(name)
        else:
            value = identifier
        validate(value, schema)
        params[name] = value
    if set(request.args) - {p["name"] for p in op["parameters"] if p["in"] == "query"}:
        raise Problem(422, "Неизвестный параметр запроса.")
    data = {}
    if "requestBody" in op:
        if not request.is_json:
            raise Problem(400, "Ожидается application/json.")
        try:
            data = request.get_json()
        except BadRequest:
            raise Problem(400, "Некорректный JSON.")
        ref = op["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        schema = schemas[ref.split("/")[-1]]
        validate(data, schema)
        for k, v in data.items():
            field = schema["properties"][k]
            if field.get("format") == "date-time":
                try:
                    data[k] = datetime.fromisoformat(v.replace("Z", "+00:00"))
                except ValueError:
                    raise Problem(422, "Неверная дата.")
            if isinstance(v, str) and "\x00" in v:
                raise Problem(422, "Недопустимый символ.")
    return params, data


def serialize(row):
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in row.items()}


def check_booking(data, old):
    merged = {**old, **data}
    if merged["end_time"] <= merged["start_time"]:
        raise Problem(422, "Конец должен быть позже начала.")
    status = merged.get("status", "pending")
    previous = old.get("status", "pending")
    transitions = {"pending": ["approved", "rejected"], "approved": ["cancelled"]}
    if previous != status and status not in transitions.get(previous, []):
        raise Problem(409, "Этот переход статуса запрещён.")
    if previous != "pending" and any(
        str(v) != str(old[k]) for k, v in data.items() if k != "status"
    ):
        raise Problem(409, "Заявка уже обработана.")
    if status == "approved" and not merged.get("calendar_event_id"):
        raise Problem(422, "Для одобрения нужен calendar_event_id.")
    if status == "rejected" and not merged.get("reject_reason"):
        raise Problem(422, "Укажите причину отказа.")
    if ("reject_reason" in data and status != "rejected") or (
        "calendar_event_id" in data and status != "approved"
    ):
        raise Problem(422, "Поле не соответствует статусу.")


@app.get("/interface/")
def interface():
    return send_from_directory(root / "src", "index.html")


@app.get("/interface/<asset>")
def interface_asset(asset):
    if asset not in ("style.css", "app.js"):
        raise Problem(404, "Файл отсутствует")
    return send_from_directory(root / "src", asset)


def enqueue_notification(conn, row, message, event_type):
    """Persist notification and recipients atomically with the booking."""
    notification = conn.execute(
        "INSERT INTO booking_notifications(booking_id,message) VALUES (%s,%s) RETURNING id",
        (row["id"], message),
    ).fetchone()
    if event_type == "booking.created":
        conn.execute(
            """INSERT INTO webhook_outbox(notification_id,recipient_id,event_type)
               SELECT %s,id,%s FROM users WHERE role='admin' AND space_id=%s""",
            (notification["id"], event_type, row["space_id"]),
        )
    else:
        conn.execute(
            "INSERT INTO webhook_outbox(notification_id,recipient_id,event_type) VALUES (%s,%s,%s)",
            (notification["id"], row["user_id"], event_type),
        )


def dispatch(resource, id=None):
    method = request.method.lower()
    if method == "head":
        method = "get"
    authenticate(method)
    op = spec["paths"]["/" + resource + ("/{id}" if id else "")][method]
    params, data = parse(op, id)
    table = sql.Identifier(tables[resource])
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
        if method == "get" and not id:
            limit, offset = params.pop("limit"), params.pop("offset")
            where = sql.SQL("")
            if params:
                where = sql.SQL(" WHERE {}=%s").format(sql.Identifier(next(iter(params))))
            query = sql.SQL("SELECT * FROM {}{} ORDER BY id LIMIT %s OFFSET %s").format(
                table, where
            )
            return jsonify(
                [serialize(r) for r in conn.execute(query, [*params.values(), limit, offset])]
            )
        if method == "post":
            id = uuid5(NAMESPACE_URL, resource + "/" + str(UUID(params["Idempotency-Key"])))
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(id),))
        query = sql.SQL("SELECT * FROM {} WHERE id=%s").format(table)
        if method != "get":
            query += sql.SQL(" FOR UPDATE")
        old = conn.execute(query, (id,)).fetchone()
        if method != "post" and not old:
            raise Problem(404, "Запись с таким идентификатором отсутствует.")
        if method == "get":
            return jsonify(serialize(old))
        if method == "delete":
            conn.execute(sql.SQL("DELETE FROM {} WHERE id=%s").format(table), (id,))
            return "", 204
        if method == "post" and old:
            if any(str(old[k]) != str(v) and old[k] != v for k, v in data.items()):
                raise Problem(409, "Ключ повтора уже использован для других данных.")
            return jsonify(serialize(old)), 201
        if resource == "bookings":
            check_booking(data, old or {})
        if method == "post":
            data["id"] = id
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
                table,
                sql.SQL(",").join(map(sql.Identifier, data)),
                sql.SQL(",").join(sql.Placeholder() for _ in data),
            )
            row = conn.execute(query, list(data.values())).fetchone()
            if resource == "bookings":
                enqueue_notification(conn, row, "Новая заявка", "booking.created")
            return jsonify(serialize(row)), 201
        assignments = sql.SQL(",").join(sql.SQL("{}=%s").format(sql.Identifier(k)) for k in data)
        row = conn.execute(
            sql.SQL("UPDATE {} SET {} WHERE id=%s RETURNING *").format(table, assignments),
            [*data.values(), id],
        ).fetchone()
        if resource == "bookings" and old["status"] != row["status"]:
            messages = {
                "approved": "Заявка одобрена",
                "rejected": "Заявка отклонена: " + (row["reject_reason"] or ""),
                "cancelled": "Бронирование отменено",
            }
            enqueue_notification(conn, row, messages[row["status"]][:500], "booking.status_changed")
        return jsonify(serialize(row))


for path, operations in spec["paths"].items():
    resource = path.split("/")[1]
    app.add_url_rule(
        path.replace("{id}", "<id>"),
        path,
        dispatch,
        defaults={"resource": resource},
        methods=[m.upper() for m in operations],
    )

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)
