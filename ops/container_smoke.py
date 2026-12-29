"""Exercise the real API and record a booking for a later volume-persistence check."""

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


def request(base, path, key, *, method="GET", data=None, expected=200, token=None):
    headers = {"X-API-Key": key}
    if token:
        headers["Idempotency-Key"] = token
    payload = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(data).encode()
    req = Request(base + path, data=payload, headers=headers, method=method)
    try:
        response = urlopen(req, timeout=10)  # noqa: S310 - URL is supplied by the operator
    except HTTPError as exc:
        response = exc
    with response:
        body = response.read()
        if response.status != expected:
            raise RuntimeError(f"{method} {path}: expected {expected}, got {response.status}")
        return json.loads(body) if body else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--state", type=Path, default=Path("tmp/module8/booking.json"))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    admin, reader = os.environ["API_ADMIN_KEY"], os.environ["API_READ_KEY"]
    if args.verify:
        previous = json.loads(args.state.read_text())
        actual = request(args.base, "/bookings/" + previous["id"], reader)
        if actual != previous:
            raise RuntimeError("Stored booking changed or was lost after container recreation")
        print("PASS: booking survived container removal/recreation with the named volume")
        return
    request(args.base, "/spaces", "", expected=401)
    spaces = request(args.base, "/spaces", reader)
    users = request(args.base, "/users", reader)
    client = next(user for user in users if user["role"] == "client")
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=30)
    booking = {
        "user_id": client["id"],
        "space_id": spaces[0]["id"],
        "start_time": start.isoformat(),
        "end_time": (start + timedelta(hours=1)).isoformat(),
        "description": "Module 8 isolated container smoke " + uuid4().hex,
    }
    request(args.base, "/bookings", reader, method="POST", data=booking, expected=403)
    invalid = {**booking, "end_time": booking["start_time"]}
    request(
        args.base,
        "/bookings",
        admin,
        method="POST",
        data=invalid,
        expected=422,
        token=str(uuid4()),
    )
    token = str(uuid4())
    created = request(
        args.base, "/bookings", admin, method="POST", data=booking, expected=201, token=token
    )
    repeated = request(
        args.base, "/bookings", admin, method="POST", data=booking, expected=201, token=token
    )
    if created["id"] != repeated["id"]:
        raise RuntimeError("Idempotent POST created a duplicate booking")
    actual = request(args.base, "/bookings/" + created["id"], reader)
    if actual != created:
        raise RuntimeError("Read-after-write mismatch")
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps(actual, indent=2), encoding="utf-8")
    print("PASS: 401, 403, 422, create/read booking and idempotent retry; state saved")


if __name__ == "__main__":
    main()
