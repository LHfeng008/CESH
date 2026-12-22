import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[2]
PRIORITY = frozenset((
))
GROUPS = ("BTC偏多", "BTC偏空", "ETH偏多", "ETH偏空", "分散偏空", "多空组合",
          "双向调仓", "分批退出", "强平复盘", "其他偏多", "其他偏空", "待核实")


def now():
    return time.time_ns() // 1_000_000


def address_of(value):
    address = value.strip().lower()
    if not re.fullmatch(r"0x[0-9a-f]{40}", address):
        raise ValueError("无效钱包地址")
    return address


def db_path():
    return Path(os.environ.get("CESH_WCI_DB", ROOT / "data" / "wci.sqlite3"))


@contextmanager
def db(path=None):
    connection = sqlite3.connect(path or db_path(), timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            yield connection
    finally:
        connection.close()


def migrate(path=None, *, rollback=False, backup=None):
    path = Path(path or db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    if rollback and (not backup or not path.is_file()):
        raise ValueError("回滚前必须指定新的备份文件")
    if backup and path.is_file():
        backup = Path(backup)
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open("xb"):
            pass
        with db(path) as source, db(backup) as destination:
            source.backup(destination)
            if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("备份校验失败")
    migration = "001_down.sql" if rollback else "001_up.sql"
    target, expected = (0, 1) if rollback else (1, 0)
    with db(path) as connection:
        if connection.execute("PRAGMA user_version").fetchone()[0] == target:
            return
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN IMMEDIATE")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == target:
            return
        if version != expected:
            raise RuntimeError(f"未知的 WCI 数据库版本 {version}")
        for statement in Path(__file__).with_name(migration).read_text(encoding="utf-8-sig").split(";"):
            if statement.strip():
                connection.execute(statement)
        connection.execute(f"PRAGMA user_version={target}")
