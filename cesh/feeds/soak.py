"""Append-only process evidence for stability verification."""
import json
import os
import time
from cesh.storage import ROOT, path, now

def log_event(kind, **details):
    folder=ROOT/"logs"
    folder.mkdir(exist_ok=True)
    sizes={}
    for suffix in ("","-wal","-shm"):
        file=path().with_name(path().name+suffix)
        sizes[suffix or "database"]=file.stat().st_size if file.exists() else None
    row=dict(kind=kind,pid=os.getpid(),utc_us=now(),monotonic=time.monotonic(),
             files_bytes=sizes,details=details)
    with (folder/"phase2_1_events.jsonl").open("a",encoding="utf8") as out:
        out.write(json.dumps(row,ensure_ascii=False)+"\n")
        out.flush()
