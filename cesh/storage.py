import os
import time
import tomllib
from pathlib import Path
from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))

def now():
    return time.time_ns() // 1000

def path():
    return (ROOT / os.getenv("CESH_DB", CONFIG["storage"]["database"])).resolve()

def engine():
    e = create_engine(URL.create("sqlite", database=str(path())), poolclass=NullPool)
    @event.listens_for(e, "connect")
    def configure(db, _):
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA recursive_triggers=ON")
        db.execute("PRAGMA busy_timeout=10000")
    return e

def init():
    from alembic import command
    from alembic.config import Config
    path().parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

def insert(db, table, **fields):
    # Table and field names supplied only by internal, fixed call sites.
    keys = list(fields)
    stmt = f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join(':'+k for k in keys)})"
    return db.execute(text(stmt), fields).lastrowid

def rows(db, sql, **params):
    return db.execute(text(sql), params).mappings().all()
