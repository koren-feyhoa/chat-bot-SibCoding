"""Run the module 5 acceptance tests on a disposable local PostgreSQL cluster."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BIN = Path(os.environ.get("PGBIN", Path(shutil.which("psql") or "psql").parent))
OUT = ROOT / "docs/module5"
env = os.environ.copy()
results = []


def exe(name):
    return str(BIN / (name + (".exe" if os.name == "nt" else "")))


def run(tool, *args, sql=None):
    proc = subprocess.run(
        [exe(tool), *map(str, args)],
        input=sql,
        capture_output=True,
        env=env,
        encoding="utf8",
        errors="replace",
        timeout=90,
    )
    if proc.returncode:
        raise RuntimeError(proc.stderr or proc.stdout)
    return proc.stdout.strip()


def query(statement, db="qa_first"):
    return run("psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-d", db, "-f", "-", sql=statement)


def expect(value, wanted):
    if value != wanted:
        raise AssertionError(f"Expected {wanted!r}; got {value!r}")


def done(detail):
    results.append(detail)
    print(f"PASS {len(results):02}: {detail}", flush=True)


def error(statement, expected):
    # A fresh psql session for each negative test. Preserve SQLSTATE before ROLLBACK.
    output = run(
        "psql",
        "-XAtq",
        "-d",
        "qa_first",
        "-f",
        "-",
        sql=f"BEGIN;\n{statement};\n\\echo :SQLSTATE\nROLLBACK;\n",
    )
    expect(output, expected)


def ddl(db):
    return "\n".join(
        line
        for line in run("pg_dump", "--schema-only", "-d", db).splitlines()
        if not line.startswith(("\\restrict", "\\unrestrict"))
    )


def contents(db, compare_times=True):
    names = query("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1", db)
    result = {}
    for name in names.splitlines():
        fields = "version" if name == "schema_migrations" and not compare_times else "*"
        result[name] = json.loads(
            query(
                f"SELECT COALESCE(json_agg(row_to_json(t)), '[]') FROM "
                f"(SELECT {fields} FROM public.{name} ORDER BY 1) t",
                db,
            )
        )
    return result


def migrate(db):
    run("psql", "-Xq", "-d", db, "-f", ROOT / "migrate.sql")


def booking(
    start="10:00", end="11:00", room=1, user=3, status="approved", event="'event'", day="01"
):
    def key(n):
        return f"'00000000-0000-0000-0000-{n:012d}'"

    return (
        "INSERT INTO bookings(user_id,space_id,start_time,end_time,description,status,calendar_event_id)"
        f" VALUES({key(user)},{key(room)},'2026-12-{day} {start}+00','2026-12-{day} {end}+00',"
        f"'QA','{status}',{event})"
    )


def race():
    a = subprocess.Popen(
        [exe("psql"), "-XAtq", "-v", "ON_ERROR_STOP=1", "-d", "qa_first"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    b = None

    def wait_for(condition):
        for _ in range(100):
            if query(condition) == "t":
                return
            time.sleep(0.05)
        raise RuntimeError("Timed out waiting for concurrent session")

    try:
        a.stdin.write("BEGIN;\n" + booking(day="03") + ";\nSELECT pg_advisory_xact_lock(31573);\n")
        a.stdin.flush()
        wait_for(
            "SELECT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory' AND objid=31573 AND granted)"
        )
        b = subprocess.Popen(
            [exe("psql"), "-XAtq", "-d", "qa_first", "-f", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**env, "PGAPPNAME": "qa_overlap"},
        )
        b.stdin.write(booking("10:30", "11:30", day="03") + ";\n\\echo :SQLSTATE\n")
        b.stdin.flush()
        wait_for(
            "SELECT EXISTS(SELECT FROM pg_stat_activity WHERE application_name='qa_overlap' AND wait_event_type='Lock')"
        )
        a.communicate("COMMIT;\n", timeout=10)
        expect(a.returncode, 0)
        expect(b.communicate(timeout=10)[0].strip(), "23P01")
        expect(query("SELECT count(*) FROM bookings WHERE start_time::date='2026-12-03'"), "1")
    finally:
        for proc in (a, b):
            if proc and proc.poll() is None:
                proc.kill()
                proc.wait()


def checks(tmp):
    for db in ("qa_first", "qa_second"):
        run("createdb", db)
        migrate(db)
    first = contents("qa_first", False)
    expect(ddl("qa_first"), ddl("qa_second"))
    expect(first, contents("qa_second", False))
    expect(
        [row["version"] for row in first["schema_migrations"]],
        ["001_create_tables", "002_add_constraints", "003_seed_data", "004_create_lab_accounts"],
    )
    expect(first["accounts"], [{"id": 1, "balance": 1000}, {"id": 2, "balance": 500}])
    done("На двух пустых базах совпали DDL, четыре версии и все учебные строки.")
    before = contents("qa_first")
    migrate("qa_first")
    expect(contents("qa_first"), before)
    done("Повторный запуск сохранил все данные и время применения каждой версии.")
    error("UPDATE accounts SET balance=-0.01 WHERE id=1", "23514")
    expect(query("SELECT balance FROM accounts WHERE id=1"), "1000.00")
    done("Отрицательный баланс отклонён (23514), начальный баланс сохранён.")
    user = "INSERT INTO users(platform,platform_user_id,fullname) VALUES ('{}',101,'QA')"
    error(user.format("tg"), "23505")
    query(user.format("max"))
    done("Дубликат tg/101 отклонён (23505), max/101 создан.")
    error(booking(user=999), "23503")
    error(booking(room=999), "23503")
    expect(query("SELECT count(*) FROM bookings"), "0")
    done("Обе неизвестные ссылки отклонены (23503); заявок 0.")
    error(booking(end="10:00"), "23514")
    error(booking(end="09:30"), "23514")
    done("Нулевой и отрицательный интервалы отклонены (23514).")
    query(booking())
    error(booking("10:30", "11:30"), "23P01")
    done("Пересечение в аудитории A отклонено (23P01).")
    query(booking("10:30", "11:30", room=2))
    query(booking("11:00", "12:00"))
    expect(query("SELECT count(*) FROM bookings WHERE status='approved'"), "3")
    done("Другая аудитория и соседний интервал разрешены; подтверждены три брони.")
    race()
    done("Вторая сессия дождалась первой и получила 23P01; сохранена одна бронь.")
    error(booking(status="rejected"), "23514")
    error(booking(event="NULL"), "23514")
    error(booking(status="unknown"), "22P02")
    done("Отказ без причины и одобрение без события отклонены (23514), неизвестный статус — 22P02.")
    error("DELETE FROM users WHERE role='admin'", "23001")
    expect(query("SELECT count(*) FROM admin_logs JOIN users ON users.id=admin_id"), "1")
    done("Удаление администратора запрещено (23001, RESTRICT); запись аудита доступна.")
    call = (
        "SELECT create_booking_with_notification('00000000-0000-0000-0000-000000000003',"
        "'00000000-0000-0000-0000-000000000001','2026-12-05 10:00Z','2026-12-05 11:00Z','QA',{})"
    )
    before = contents("qa_first")
    error(call.format("''"), "23514")
    expect(contents("qa_first"), before)
    query(call.format("'QA notification'"))
    expect(
        query("SELECT count(*) FROM booking_notifications JOIN bookings ON bookings.id=booking_id"),
        "1",
    )
    done(
        "Ошибка записи уведомления откатила обе записи. При корректном тексте сохранена связанная пара."
    )
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run("pg_dump", "-Fc", "-d", "qa_first", "-f", tmp / "booking.dump")
    start = time.perf_counter()
    run("createdb", "qa_restore")
    run("pg_restore", "--exit-on-error", "-d", "qa_restore", tmp / "booking.dump")
    seconds = time.perf_counter() - start
    expect(ddl("qa_first"), ddl("qa_restore"))
    actual = contents("qa_first")
    expect(actual, contents("qa_restore"))
    counts = ", ".join(f"{name}={len(rows)}" for name, rows in actual.items())
    done(f"Копия {stamp}; восстановление {seconds:.2f} с. DDL и все строки совпали: {counts}.")
    (OUT / "booking_qa_results.md").write_text(
        "# Приёмка схемы бронирований PostgreSQL\n\n"
        + run("psql", "--version")
        + "\n\nКоманда проверки из корня: "
        + "'python docs/module5/qa/check_bookings.py'. Нужны PostgreSQL и каталог bin в PGBIN. "
        + "Проверка создаёт временный кластер только на localhost и удаляет его после остановки.\n\n"
        + "\n".join(f"{i}. **Пройден.** {item}" for i, item in enumerate(results, 1))
        + "\n",
        encoding="utf8",
    )
    (OUT / "booking_restore.md").write_text(
        "# Проверка копии базы бронирования\n\n"
        + results[-1]
        + "\n\nИсточник — отдельная база qa_first с тестовыми бронированиями. "
        + "Копия создана pg_dump -Fc. Восстановление выполнено pg_restore --exit-on-error в новую qa_restore. "
        + "Сверены выгрузки схем, включая индексы и ограничения, и содержимое всех таблиц. "
        + "Время включает создание пустой базы и восстановление на локальном стенде.\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="sibcoding_bookings_") as folder:
        tmp = Path(folder)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env.update(
            PGHOST="127.0.0.1",
            PGPORT=str(port),
            PGUSER="qa",
            PGDATABASE="postgres",
            PGPASSWORD=uuid.uuid4().hex,
            PGCLIENTENCODING="UTF8",
            PGTZ="UTC",
        )
        pw = tmp / "pw"
        pw.write_text(env["PGPASSWORD"])
        run(
            "initdb",
            "-D",
            tmp / "db",
            "-U",
            "qa",
            "-A",
            "scram-sha-256",
            "--pwfile=" + str(pw),
            "--encoding=UTF8",
            "--locale=C",
        )
        subprocess.run(
            [
                exe("pg_ctl"),
                "-D",
                str(tmp / "db"),
                "-l",
                str(tmp / "server.log"),
                "-o",
                f"-h 127.0.0.1 -p {port}",
                "-w",
                "start",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            checks(tmp)
        finally:
            run("pg_ctl", "-D", tmp / "db", "-m", "fast", "-w", "stop")
