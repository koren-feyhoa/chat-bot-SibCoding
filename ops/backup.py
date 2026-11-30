"""Full or differential logical archive for a single PostgreSQL database."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

BLOCK = 4096


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        shutil.copyfile(source, temp)
        if digest(source) != digest(temp):
            raise IOError("Checksum mismatch while copying archive")
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)


def make_delta(base, current, dest):
    with (
        zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED) as z,
        base.open("rb") as old,
        current.open("rb") as new,
    ):
        i = 0
        while data := new.read(BLOCK):
            if old.read(BLOCK) != data:
                z.writestr(str(i), data)
            i += 1
        z.writestr(
            "manifest.json",
            json.dumps(
                dict(
                    base=base.name,
                    base_sha256=digest(base),
                    sha256=digest(current),
                    size=current.stat().st_size,
                    block=BLOCK,
                )
            ),
        )


def assemble(archive, dest):
    if archive.suffix == ".dump":
        shutil.copyfile(archive, dest)
        return
    with zipfile.ZipFile(archive) as z:
        m = json.loads(z.read("manifest.json"))
        if Path(m["base"]).name != m["base"]:
            raise ValueError("Invalid base filename")
        base = archive.parent / m["base"]
        if digest(base) != m["base_sha256"]:
            raise ValueError("Base checksum mismatch")
        shutil.copyfile(base, dest)
        with dest.open("r+b") as stream:
            for entry in z.namelist():
                if entry != "manifest.json":
                    stream.seek(int(entry) * m["block"])
                    stream.write(z.read(entry))
            stream.truncate(m["size"])
        if digest(dest) != m["sha256"]:
            raise ValueError("Reconstructed dump checksum mismatch")


def pg(cfg, tool, *args, capture=False):
    env = {**os.environ, **cfg["connection"], "PGCONNECT_TIMEOUT": "5"}
    result = subprocess.run(
        [str(Path(cfg["bin"]) / (tool + ".exe")), *map(str, args)],
        env=env,
        check=True,
        capture_output=capture,
        text=True,
        encoding="utf8",
    )
    return result.stdout.strip() if capture else None


def ensure_lab(cfg):
    # Only the separately initialized teaching cluster uses automatic startup.
    if cfg.get("lab_cluster"):
        directory = cfg["lab_cluster"]
        ctl = str(Path(cfg["bin"]) / "pg_ctl.exe")
        if subprocess.run([ctl, "status", "-D", directory], capture_output=True).returncode:
            subprocess.run(
                [
                    ctl,
                    "-D",
                    directory,
                    "-l",
                    str(Path(directory).parent / "postgres.log"),
                    "-w",
                    "start",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )


def backup(cfg, mode):
    local, cloud = Path(cfg["local"]), Path(cfg["cloud"])
    local.mkdir(parents=True, exist_ok=True)
    if not cloud.parent.is_dir():
        raise FileNotFoundError("OneDrive directory is unavailable")
    ensure_lab(cfg)
    with tempfile.TemporaryDirectory(dir=local) as folder:
        tmp = Path(folder)
        current = tmp / "current.dump"
        pg(cfg, "pg_dump", "-Fc", "-f", current)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        bases = sorted(local.glob("full-*.dump"))
        if mode == "full" or not bases:
            dest = local / f"full-{stamp}.dump"
            publish(current, dest)
        else:
            base = bases[-1]
            diff = tmp / "difference.zip"
            make_delta(base, current, diff)
            check = tmp / "check.dump"
            # Validate from the final archive directory before mirroring.
            dest = local / f"diff-{stamp}.zip"
            publish(diff, dest)
            assemble(dest, check)
            if digest(check) != digest(current):
                raise IOError("Differential verification failed")
            if not (cloud / base.name).exists() or digest(cloud / base.name) != digest(base):
                publish(base, cloud / base.name)
        publish(dest, cloud / dest.name)
        return dest


def restore(cfg, archive, db):
    ensure_lab(cfg)
    if db == cfg["connection"]["PGDATABASE"]:
        raise ValueError("Choose a new database name")
    with tempfile.TemporaryDirectory() as folder:
        dump = Path(folder) / "restored.dump"
        assemble(archive, dump)
        pg(cfg, "createdb", db)
        pg(cfg, "pg_restore", "--single-transaction", "--exit-on-error", "-d", db, dump)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["full", "diff", "restore"])
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--db")
    args = parser.parse_args()
    cfg = json.loads(args.config.read_text("utf-8-sig"))
    if args.action == "restore":
        if not args.archive or not args.db:
            parser.error("restore requires --archive and --db")
        restore(cfg, args.archive, args.db)
    else:
        print(backup(cfg, args.action))
