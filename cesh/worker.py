import msvcrt
import os
import time
from .maintenance import backup
from .storage import CONFIG, ROOT, engine, insert, now

def paths():
    folder=ROOT/"logs"
    folder.mkdir(exist_ok=True)
    return folder/"worker.lock", folder/"worker.ready", folder/"worker.stop"

def serve():
    lock,ready,stop=paths()
    with lock.open("a+b") as handle:
        handle.seek(0)
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        try:
            stop.unlink(missing_ok=True)
            interval=CONFIG["maintenance"]["backup_hours"]*3600
            next_backup=0
            while not stop.exists():
                if time.monotonic()>=next_backup:
                    file=backup()
                    with engine().begin() as db:
                        insert(db,"system_events",recorded_at=now(),kind="backup_verified",detail=str(file))
                    next_backup=time.monotonic()+interval
                tag=os.environ.get("CESH_START_TAG",str(os.getpid()))
                if not ready.exists() or ready.read_text()!=tag:
                    ready.write_text(tag)
                for _ in range(CONFIG["maintenance"]["poll_seconds"]):
                    if stop.exists():
                        break
                    time.sleep(1)
        finally:
            ready.unlink(missing_ok=True)
            handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
