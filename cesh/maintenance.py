import base64
import gzip
import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from alembic.config import Config
from alembic.script import ScriptDirectory
from .storage import ROOT, CONFIG, path

def ro(file):
    return sqlite3.connect(Path(file).resolve().as_uri()+"?mode=ro",uri=True)

def validate(db):
    if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Integrity check failed")
    head = ScriptDirectory.from_config(Config(str(ROOT/"alembic.ini"))).get_current_head()
    if db.execute("SELECT version_num FROM alembic_version").fetchall()!=[(head,)]:
        raise ValueError("Unexpected schema revision")
    for payload,digest in db.execute("SELECT payload,content_hash FROM raw_data_records"):
        if (hashlib.sha256(payload).hexdigest() if payload is not None else None)!=digest:
            raise ValueError("Raw content hash mismatch")
    return head

def copy_database(source,target):
    from contextlib import closing
    target = Path(target).resolve()
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp = tempfile.mkstemp(dir=target.parent)
    os.close(fd)
    try:
        with closing(ro(source)) as src, closing(sqlite3.connect(tmp)) as dest:
            src.backup(dest)
            validate(dest)
        os.link(tmp,target)  # Publish only after verification; never overwrite.
    finally:
        Path(tmp).unlink(missing_ok=True)
    return target

def backup():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return copy_database(path(),ROOT/CONFIG["storage"]["backups"]/f"{stamp}-{uuid.uuid4().hex}.sqlite3")

def archive(day):
    from contextlib import closing
    from datetime import date, timedelta
    start = datetime.combine(date.fromisoformat(day),datetime.min.time(),timezone.utc)
    stop = start+timedelta(days=1)
    target = path().parent/"archive"/day[:4]/day[5:7]/f"{day}-{uuid.uuid4().hex}.jsonl.gz"
    target.parent.mkdir(parents=True,exist_ok=True)
    temp = target.with_suffix(".part")
    try:
        with closing(ro(path())) as db, gzip.open(temp,"xt",encoding="utf-8") as out:
            db.row_factory=sqlite3.Row
            for row in db.execute("SELECT * FROM raw_data_records WHERE received_at>=? AND received_at<? ORDER BY id",
                                  (int(start.timestamp())*1000000,int(stop.timestamp())*1000000)):
                item=dict(row)
                payload=item.pop("payload")
                item["payload_base64"]=base64.b64encode(payload).decode() if payload is not None else None
                out.write(json.dumps(item,ensure_ascii=False)+"\n")
        os.link(temp,target)
    finally:
        temp.unlink(missing_ok=True)
    return target
