import os
import signal
import sqlite3
import sys
import tarfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = os.environ.get("DB_PATH", "/data/helpdesk.db")
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/data/uploads")
BACKUP_DIR = os.environ.get("BACKUP_DIR", "/backups")
BACKUP_INTERVAL = int(os.environ.get("BACKUP_INTERVAL", "3600"))
BACKUP_KEEP = int(os.environ.get("BACKUP_KEEP", "7"))

stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
signal.signal(signal.SIGINT, lambda *_: stop.set())


def now_ts():
    return datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y%m%d-%H%M%S")


def do_backup():
    Path(BACKUP_DIR).mkdir(parents=True, exist_ok=True)
    ts = now_ts()
    archive = os.path.join(BACKUP_DIR, f"helpdesk-{ts}.tar.gz")
    tmp_db = os.path.join(BACKUP_DIR, f".tmp-{ts}.db")
    try:
        src = sqlite3.connect(DB_PATH, timeout=30)
        dst = sqlite3.connect(tmp_db)
        src.backup(dst)
        src.close()
        dst.close()

        with tarfile.open(archive, "w:gz") as tar:
            tar.add(tmp_db, arcname="helpdesk.db")
            if os.path.isdir(UPLOAD_DIR):
                tar.add(UPLOAD_DIR, arcname="uploads")
        print(f"[backup] Сақталды: {archive}", flush=True)
    finally:
        try:
            os.remove(tmp_db)
        except FileNotFoundError:
            pass
    return archive


def rotate():
    files = sorted(Path(BACKUP_DIR).glob("helpdesk-*.tar.gz"))
    while len(files) > BACKUP_KEEP:
        old = files.pop(0)
        old.unlink()
        print(f"[backup] Ескі архив өшірілді: {old.name}", flush=True)


def list_backups():
    files = sorted(Path(BACKUP_DIR).glob("helpdesk-*.tar.gz"))
    if not files:
        print("Сақтық көшірмелер жоқ.", flush=True)
        return
    for f in files:
        size = f.stat().st_size
        print(f"  {f.name}  {size // 1024} КБ", flush=True)


def restore(target):
    files = sorted(Path(BACKUP_DIR).glob("helpdesk-*.tar.gz"))
    if not files:
        print("[restore] Сақтық көшірмелер жоқ.", flush=True)
        sys.exit(1)
    if target == "latest":
        archive = files[-1]
    else:
        matches = [f for f in files if target in f.name]
        if not matches:
            print(f"[restore] Табылмады: {target}", flush=True)
            sys.exit(1)
        archive = matches[0]
    print(f"[restore] Қалпына келтіру: {archive.name}", flush=True)
    extract_dir = Path(BACKUP_DIR) / "restore_tmp"
    extract_dir.mkdir(exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(extract_dir, filter="data")
    restored_db = extract_dir / "helpdesk.db"
    if restored_db.exists():
        import shutil
        shutil.copy2(restored_db, DB_PATH)
        print(f"[restore] DB → {DB_PATH}", flush=True)
    restored_uploads = extract_dir / "uploads"
    if restored_uploads.is_dir():
        import shutil
        shutil.copytree(restored_uploads, UPLOAD_DIR, dirs_exist_ok=True)
        print(f"[restore] uploads → {UPLOAD_DIR}", flush=True)
    import shutil
    shutil.rmtree(extract_dir, ignore_errors=True)
    print("[restore] Аяқталды.", flush=True)


def main():
    args = sys.argv[1:]
    if "--list" in args:
        list_backups()
        return
    if "--restore" in args:
        idx = args.index("--restore")
        target = args[idx + 1] if idx + 1 < len(args) else "latest"
        restore(target)
        return
    once = "--once" in args
    print(f"[backup] іске қосылды: интервал={BACKUP_INTERVAL}s, сақтау={BACKUP_KEEP}", flush=True)
    while not stop.is_set():
        try:
            do_backup()
            rotate()
        except Exception as err:
            print(f"[backup] қате: {err}", flush=True)
        if once:
            break
        stop.wait(BACKUP_INTERVAL)
    print("[backup] тоқтатылды", flush=True)


if __name__ == "__main__":
    main()
