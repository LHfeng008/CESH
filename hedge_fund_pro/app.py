import csv
import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DB = ROOT.parent / "data" / "cesh.sqlite3"
app = FastAPI(title="CESH AI Hedge Fund Pro")


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.headers.get("host") not in {"localhost:8000", "127.0.0.1:8000"}:
        return JSONResponse({"detail": "仅允许本机访问"}, 403)
    return await call_next(request)


def rows(sql, args=()):
    try:
        with closing(sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True, timeout=.2)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, args)]
    except sqlite3.Error as exc:
        raise HTTPException(503, "历史库暂不可读") from exc


@app.get("/api/health")
def health():
    return {"version": "3.1", "mode": "PAPER_ONLY", "source": "CESH 历史库", "revision": rows("SELECT version_num FROM alembic_version")[0]["version_num"]}


@app.get("/api/data-quality")
def quality():
    record = rows("""SELECT count(*) count, min(event_time) first, max(event_time) latest,
        max(received_at) received FROM feed_observations
        WHERE kind='bars' AND data_status!='TEST'""")[0]
    return record | {"path": str(DB), "bytes": DB.stat().st_size}


@app.get("/api/markets")
def markets():
    return rows("""SELECT DISTINCT f.market_id, j.source FROM feed_observations f
        JOIN collection_jobs j ON j.id=f.job_id
        WHERE f.kind='bars' AND f.data_status!='TEST' AND f.market_id IS NOT NULL
        ORDER BY j.source,f.market_id""")


def coverage():
    return rows("""SELECT j.source, f.market_id, count(*) AS records,
        min(f.event_time) AS first_utc_us, max(f.event_time) AS last_utc_us,
        max(f.received_at) AS last_received_utc_us
        FROM feed_observations f JOIN collection_jobs j ON j.id=f.job_id
        WHERE f.kind='bars' AND f.data_status!='TEST'
        GROUP BY j.source, f.market_id ORDER BY j.source, f.market_id""")


@app.get("/api/data-coverage")
def data_coverage():
    return coverage()


def csv_download(filename, fields, records):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(records)
    return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})


@app.get("/api/data-download/coverage")
def download_coverage():
    return csv_download("cesh-coverage.csv",
                        ("source", "market_id", "records", "first_utc_us", "last_utc_us", "last_received_utc_us"),
                        coverage())


@app.get("/api/data-download/candles")
def download_candles(source: str, market: str, limit: int = Query(1000, ge=1, le=10000)):
    records = rows("""SELECT j.source, f.market_id, f.event_time AS event_utc_us,
        f.received_at AS received_utc_us, f.raw_id, f.data_status, f.values_json
        FROM feed_observations f JOIN collection_jobs j ON j.id=f.job_id
        WHERE f.kind='bars' AND f.data_status!='TEST' AND j.source=? AND f.market_id=?
        ORDER BY f.event_time DESC, f.id DESC LIMIT ?""", (source, market, limit))
    if not records:
        raise HTTPException(404, "该来源和标的没有 K 线记录")
    fields = ("source", "market_id", "event_utc_us", "received_utc_us", "raw_id", "data_status",
              "open", "high", "low", "close", "volume", "confirmed", "close_time_ms")
    for row in records:
        values = json.loads(row.pop("values_json"))
        for field in fields[6:]:
            row[field] = values.get(field)
    return csv_download("cesh-candles.csv", fields, reversed(records))


def candles(source, market, limit):
    records = rows("""SELECT f.event_time, f.raw_id, f.received_at, f.values_json
        FROM feed_observations f JOIN collection_jobs j ON j.id=f.job_id
        WHERE f.market_id=? AND j.source=? AND f.kind='bars' AND f.data_status!='TEST'
        AND f.event_time IS NOT NULL ORDER BY f.event_time DESC,f.id DESC LIMIT ?""", (market, source, limit * 3))
    result = {}
    for row in records:
        values = json.loads(row.pop("values_json"))
        if str(values.get("confirmed")) != "1" and not (
            values.get("close_time_ms") is not None and values["close_time_ms"] * 1000 < row["received_at"]
        ):
            continue
        result.setdefault(row["event_time"], row | {key: float(values[key]) for key in ("open","high","low","close","volume")})
        if len(result) >= limit:
            break
    return sorted(result.values(), key=lambda row: row["event_time"])


@app.get("/api/candles")
def chart(source: str, market: str, limit: int = Query(120, ge=2, le=5000),
          minutes: int = Query(1, ge=1, le=1440)):
    bars = candles(source, market, min(5000, limit * minutes))
    if minutes == 1:
        return bars
    minute = 60_000_000
    groups = {}
    width = minutes * minute
    for bar in bars:
        start = bar["event_time"] // width * width
        groups.setdefault(start, []).append(bar)
    return [
        {"event_time": start, "open": group[0]["open"], "close": group[-1]["close"],
         "high": max(x["high"] for x in group), "low": min(x["low"] for x in group),
         "volume": sum(x["volume"] for x in group)}
        for start, group in groups.items()
        if len(group) == minutes and all(x["event_time"] == start+i*minute for i,x in enumerate(group))
    ]


def replay(bars, initial, bps, strategy="sma"):
    if len(bars) < 22 or any(b["event_time"] - a["event_time"] != 60_000_000 for a,b in zip(bars,bars[1:])):
        raise ValueError("需要至少 22 根连续、已确认的分钟 K 线")
    cost = bps / 10000
    cash, quantity = initial, 0
    trades, equity = [], []
    for i, bar in enumerate(bars):
        if i >= 21:
            previous = bars[i-1]["close"] if strategy == "sma" else sum(x["close"] for x in bars[i-5:i])/5
            average = sum(x["close"] for x in bars[i-21:i-1]) / 20
            if previous > average and not quantity:
                quantity = cash / (bar["open"] * (1 + cost))
                cash = 0
                trades.append({"time": bar["event_time"], "side": "买入", "price": bar["open"]})
            elif previous <= average and quantity:
                cash = quantity * bar["open"] * (1 - cost)
                quantity = 0
                trades.append({"time": bar["event_time"], "side": "卖出", "price": bar["open"]})
        equity.append({"time": bar["event_time"], "value": cash + quantity * bar["close"]})
    return {"equity": equity, "trades": trades, "initial": initial, "combined_cost_bps": bps, "open_quantity": quantity}


@app.post("/api/backtests")
def backtest(source: str, market: str, initial: float = Query(500, gt=0, le=1e9), cost_bps: float = Query(10, ge=0, le=1000), limit: int = Query(120, ge=22, le=5000), strategy: str = Query("sma", pattern="^(sma|dual)$")):
    try:
        return replay(candles(source, market, limit), initial, cost_bps, strategy)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


app.mount("/assets", StaticFiles(directory=ROOT / "dist/assets", check_dir=False), name="assets")


@app.get("/")
@app.get("/{page}")
def home(page: str = "dashboard"):
    if page not in {"dashboard","markets","scanner","research","strategies","backtest","paper",
                    "portfolio","risk","onchain","data","jobs","notifications","settings"}:
        raise HTTPException(404)
    bundle = ROOT / "dist/index.html"
    if not bundle.exists():
        raise HTTPException(503, "前端尚未构建，请运行启动脚本")
    return FileResponse(bundle, headers={"Cache-Control": "no-store"})
