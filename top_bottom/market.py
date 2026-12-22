"""Public feeds and independent UTC candle storage."""
import json
import math
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal, NamedTuple

import httpx
from cesh.feeds.parsing import candle

ROOT = Path(__file__).resolve().parent
DB = ROOT / "state" / "tb.sqlite3"
INTERVALS = dict(zip(("1m","5m","15m","30m","1h","4h","1d","1w"),
                     (60,300,900,1800,3600,14400,86400,604800)))
Exchange = Literal["binance","okx"]
Market = Literal["spot","perp"]
Symbol = Literal["BTCUSDT","ETHUSDT"]
Interval = Literal["1m","5m","15m","30m","1h","4h","1d","1w"]
COLUMNS = ("exchange","market","symbol","interval","time","end","open","high","low",
           "close","volume","quote","trades","buy","confirmed","received","transport","raw")


class Key(NamedTuple):
    exchange: Exchange
    market: Market
    symbol: Symbol
    interval: Interval

    @property
    def instrument(self):
        if self.exchange == "binance":
            return self.symbol
        return self.symbol[:-4] + "-USDT" + ("-SWAP" if self.market == "perp" else "")

    @property
    def bar(self):
        if self.exchange == "binance" or self.interval.endswith("m"):
            return self.interval
        return self.interval.upper() + ("utc" if self.interval in ("1d","1w") else "")


def now():
    return time.time_ns() // 1_000_000


@contextmanager
def connection():
    with closing(sqlite3.connect(DB, timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        yield conn


def initialize():
    DB.parent.mkdir(exist_ok=True)
    with connection() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            conn.executescript("BEGIN;\n" + (ROOT / "migration.sql").read_text() + "\nCOMMIT;")
            version = 1
        if version == 1:
            conn.executescript("BEGIN;\n" + (ROOT / "migration_2.sql").read_text() + "\nCOMMIT;")
            version = 2
        if version == 2:
            conn.executescript("BEGIN;\n" + (ROOT / "migration_3.sql").read_text() + "\nCOMMIT;")
            version = 3
        if version != 3:
            raise RuntimeError(f"Unknown schema {version}")


def normalize(key, row, received, transport="rest", closed=None):
    okx = key.exchange == "okx"
    parsed = candle(row, okx=okx)["values"]
    start = int(row[0])
    width = INTERVALS[key.interval] * 1000
    offset = 345600000 if key.interval == "1w" else 0
    end = start + width
    o,h,l,c,v = (float(parsed[k]) for k in ("open","high","low","close","volume"))
    if (start < 1_500_000_000_000 or start > received or (start-offset) % width
        or not all(math.isfinite(x) for x in (o,h,l,c,v))
        or not 0 < l <= min(o,c) <= max(o,c) <= h or v < 0):
        raise ValueError("K 线价格或时间边界无效")
    if not okx and int(row[6])+1 != end:
        raise ValueError("K 线结束时间不匹配")
    confirmed = end <= received and (str(row[8]) == "1" if okx else closed is not False)
    quote = float(row[7])
    buy = None if okx else float(row[9])
    trades = None if okx else int(row[8])
    if not math.isfinite(quote) or quote < 0 or (buy is not None and not 0 <= buy <= v):
        raise ValueError("K 线成交量字段无效")
    return (*key,start,end,o,h,l,c,v,quote,trades,buy,int(confirmed),received,transport,
            json.dumps(row,separators=(",",":")))


def save(rows):
    names = ",".join(COLUMNS)
    values = ",".join("?" for _ in COLUMNS)
    updates = ",".join(f"{col}=excluded.{col}" for col in COLUMNS[4:])
    with connection() as conn:
        conn.executemany(f"""INSERT INTO bars({names}) VALUES({values})
            ON CONFLICT(exchange,market,symbol,interval,time) DO UPDATE SET {updates}
            WHERE excluded.confirmed > bars.confirmed OR
             (excluded.confirmed=bars.confirmed AND excluded.received >= bars.received)""", rows)


def read(key, limit=300, before=2**63-1, confirmed=False, start=0):
    with connection() as conn:
        rows = conn.execute("""SELECT * FROM bars WHERE exchange=? AND market=? AND symbol=?
            AND interval=? AND time>=? AND time<? AND confirmed>=?
            ORDER BY time DESC LIMIT ?""", (*key,start,before,int(confirmed),limit))
        return [{k: r[k] for k in COLUMNS if k != "raw"} for r in reversed(list(rows))]


def gaps(rows):
    return [{"from": a["end"], "until": b["time"]} for a,b in zip(rows,rows[1:]) if a["end"] != b["time"]]


async def fetch(client, key, limit=300, before=None):
    if key.exchange == "okx":
        url = "https://www.okx.com/api/v5/market/history-candles"
        params = dict(instId=key.instrument,bar=key.bar,limit=min(limit,300))
        if before is not None:
            params["after"] = before
    else:
        url = ("https://data-api.binance.vision/api/v3/klines" if key.market == "spot"
               else "https://fapi.binance.com/fapi/v1/klines")
        params = dict(symbol=key.instrument,interval=key.bar,limit=min(limit,1000))
        if before is not None:
            params["endTime"] = before-1
    response = await client.get(url, params=params)
    response.raise_for_status()
    data = response.json()
    if key.exchange == "okx":
        if data["code"] != "0":
            raise ValueError(f'OKX {data["code"]}: {data["msg"]}')
        data = data["data"]
    if not isinstance(data,list):
        raise ValueError("交易所响应格式无效")
    received = now()
    rows = sorted(normalize(key,r,received) for r in data)
    save(rows)
    return rows


def client():
    return httpx.AsyncClient(timeout=10, headers={"User-Agent":"CESH-top-bottom/1.0",
                            "Cache-Control":"no-cache"})
