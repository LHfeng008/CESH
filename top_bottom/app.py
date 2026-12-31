import asyncio
import os
from urllib.parse import urlsplit
from cesh.feeds.network import connect_host
from collections import deque
faults=deque(maxlen=100)
hub_enabled=os.getenv("CESH_MARKET_HUB","1")!="0"
import csv
import io
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from websockets.asyncio.client import connect

from cesh.wci.api import router as wci_router

from . import market as m
from .absorption_api import router as absorption_router
from .absorption_archive import ROOT as ABSORPTION_ROOT
from .derivatives import observations, snapshot
from .patterns import divergence, scan
from .reversals import detect
from .services import observe_alerts, router as services_router
from .research import backtest, indicators, score, swings

LOG = logging.getLogger("uvicorn.error")
SYMBOLS = ("BTCUSDT","ETHUSDT")
SOURCES = tuple((e,k) for e in ("binance","okx") for k in ("spot","perp"))
tasks = {}
jobs = {}
errors = {}
streams = {}
locks = {}
started = time.monotonic()
mode = "stopped"


def key(exchange:m.Exchange="okx", market:m.Market="spot", symbol:m.Symbol="BTCUSDT",
        interval:m.Interval="15m") -> m.Key:
    return m.Key(exchange,market,symbol,interval)


Key = Annotated[m.Key,Depends(key)]


async def refresh(k, limit=300, before=None):
    source = k.exchange,k.market
    async with locks.setdefault(k.exchange,asyncio.Lock()):
        try:
            async with m.client() as http:
                rows = await m.fetch(http,k,limit,before)
            errors.pop("/".join(k),None)
            return rows
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            errors["/".join(k)] = {"reason":message,"time":m.now()}
            if getattr(getattr(exc,"response",None),"status_code",0) in (418,429):
                await asyncio.sleep(60)
            raise RuntimeError(message) from exc
        finally:
            await asyncio.sleep(.14)


async def collect(exchange, market):
    if hub_enabled and exchange=="binance" and market=="perp":
        errors["binance/perp/klines"]={"reason":"HTTP 451 RESTRICTED, REST paused","time":m.now()}
        return
    while True:
        for interval in m.INTERVALS:
            for symbol in SYMBOLS:
                k = m.Key(exchange,market,symbol,interval)
                try:
                    await refresh(k)
                except RuntimeError as exc:
                    LOG.warning("REST %s %s",k,exc)
                    if exchange == "binance" and market == "perp":
                        await asyncio.sleep(5)
        await asyncio.sleep(35)


async def websocket_feed(exchange, market):
    label = f"{exchange}/{market}"
    state = streams.setdefault(label,{"connected":False,"reconnects":0})
    keys = [m.Key(exchange,market,s,i) for s in SYMBOLS for i in m.INTERVALS]
    if exchange == "okx":
        url = "wss://ws.okx.com:443/ws/v5/business"
        lookup = {(k.instrument,"candle"+k.bar):k for k in keys}
    else:
        root = ("wss://data-stream.binance.vision/stream" if market == "spot"
                else "wss://fstream.binance.com/market/stream")
        lookup = {f"{k.symbol.lower()}@kline_{k.bar}":k for k in keys}
        url = root+"?streams="+"/".join(lookup)
    attempts = 0
    seen = {}
    host=urlsplit(url).hostname
    while True:
        try:
            target=await asyncio.to_thread(connect_host,host) if hub_enabled else host
            async with connect(url,host=target,port=443,open_timeout=8,close_timeout=2) as ws:
                seen.clear()
                state.update(expected=len(keys),valid=0,subscribed=0,ack=0,opened=m.now(),paused=False)
                if exchange == "okx":
                    await ws.send(json.dumps({"op":"subscribe","args":[
                        {"instId":i,"channel":c} for i,c in lookup]}))
                while True:
                    try:
                        payload = await asyncio.wait_for(ws.recv(),22)
                    except TimeoutError:
                        if exchange != "okx":
                            raise
                        await ws.send("ping")
                        payload = await asyncio.wait_for(ws.recv(),8)
                    if m.now()-max(state["opened"],state.get("last",0))>45000:
                        raise TimeoutError("no valid market messages")
                    if payload == "pong":
                        continue
                    d = json.loads(payload)
                    received = m.now()
                    if exchange == "okx":
                        if d.get("event") == "error":
                            raise ValueError(d.get("msg","subscription error"))
                        if d.get("event")=="subscribe":state["ack"]+=1
                        if "data" not in d:
                            continue
                        arg = d["arg"]
                        k = lookup[(arg["instId"],arg["channel"])]
                        rows = [m.normalize(k,r,received,"ws") for r in d["data"]]
                    else:
                        k = lookup[d["stream"]]
                        b = d["data"]["k"]
                        row = [b[n] for n in ("t","o","h","l","c","v","T","q","n","V")]
                        rows = [m.normalize(k,row,received,"ws",b["x"])]
                    if not rows:continue
                    m.save(rows)
                    end=max(r[5] for r in rows)
                    if end<received-10000 or min(r[4] for r in rows)>received+5000:continue
                    if k in seen and min(r[4] for r in rows)>seen[k]:
                        faults.append(dict(at=received,source=label,error="candle gap "+k.symbol+" "+k.interval))
                    seen[k]=max(end,seen.get(k,0))
                    state.update(connected=True,last=received,error=None,valid=state["valid"]+1,subscribed=len(seen))
                    if received-state["opened"]>60000:attempts=0
        except Exception as exc:
            state.update(connected=False,error=f"{type(exc).__name__}: {exc}",
                         reconnects=state["reconnects"]+1)
            state["disconnected"]=m.now()
            faults.append(dict(at=m.now(),source=label,error=type(exc).__name__))
            attempts+=1
            if attempts>=6 or "451" in str(exc):
                state["paused"]=True
                return
            await asyncio.sleep(2**attempts)
        finally:
            state["connected"] = False


async def derivatives_loop():
    while True:
        async def source(exchange):
            async with m.client() as http:
                for symbol in SYMBOLS:
                    k = m.Key(exchange,"perp",symbol,"1m")
                    for kind,error in await snapshot(http,k):
                        name = f"{exchange}/perp/{symbol}/{kind}"
                        if error:
                            errors[name] = {"reason":error,"time":m.now()}
                        else:
                            errors.pop(name,None)
        results = await asyncio.gather(*(source(e) for e in ("okx","binance")),return_exceptions=True)
        for result in results:
            if isinstance(result,Exception):
                LOG.warning("Derivatives worker error: %s",result)
        await asyncio.sleep(300)


def start():
    global mode
    if tasks:
        return
    for source in SOURCES:
        for func in (collect,websocket_feed):
            tasks[(*source,func.__name__)] = asyncio.create_task(func(*source))
    tasks[("derivatives",)] = asyncio.create_task(derivatives_loop())
    mode = "running"


async def stop(state="stopped"):
    global mode
    pending = list(tasks.values())
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending,return_exceptions=True)
    tasks.clear()
    mode = state


@asynccontextmanager
async def lifespan(app):
    m.initialize()
    start()
    async def alert_loop():
        while True:
            try:
                await asyncio.to_thread(observe_alerts)
            except Exception:
                LOG.exception("Alert scan failed")
            await asyncio.sleep(5)
    notifier = asyncio.create_task(alert_loop())
    yield
    notifier.cancel()
    await asyncio.gather(notifier,return_exceptions=True)
    await stop()
    active = [j["task"] for j in jobs.values() if not j["task"].done()]
    for task in active:
        task.cancel()
    await asyncio.gather(*active,return_exceptions=True)


app = FastAPI(title="CESH 顶底猎手",lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1"])
app.include_router(services_router)
app.include_router(absorption_router)
app.include_router(wci_router)
prefix = "/api/tb"


def local_origin(host, origin):
    return not origin or origin in {f"http://{host}",f"https://{host}"}


@app.middleware("http")
async def restrict_mutations(request: Request, call_next):
    if request.method not in ("GET","HEAD","OPTIONS") and not local_origin(
        request.headers.get("host"),request.headers.get("origin")
    ):
        return JSONResponse({"detail":"禁止跨站操作"},status_code=403)
    return await call_next(request)


@app.get(prefix+"/health")
def health():
    with m.connection() as db:
        db.execute("SELECT 1 FROM bars LIMIT 1").fetchone()
    return {"collector":mode,"websockets":streams,"faults":list(faults),"errors":errors,"database":"ok",
            "database_bytes":m.DB.stat().st_size,"uptime":round(time.monotonic()-started),
            "utc_ms":m.now()}


@app.post(prefix+"/collector/{action}")
async def collector(action:str):
    if action in ("start","resume"):
        start()
    elif action in ("pause","stop"):
        await stop("paused" if action=="pause" else "stopped")
    else:
        raise HTTPException(404,"未知采集操作")
    LOG.info("Collector %s",action)
    return health()


@app.get(prefix+"/klines")
def klines(k:Key, limit:int=Query(300,ge=1,le=3000),before:int=Query(2**63-1,ge=0,le=2**63-1)):
    return m.read(k,limit,before)


@app.get(prefix+"/indicators")
def indicator_api(k:Key):
    return indicators(m.read(k,600,confirmed=True))


@app.get(prefix+"/scores")
def scores(k:Key):
    return score(k.interval,indicator_api(k))


@app.get(prefix+"/structure")
def structure(k:Key, size:int=Query(3,ge=2,le=10)):
    return list(swings(m.read(k,600,confirmed=True),size))


@app.get(prefix+"/signals")
def signals(k:Key):
    bars=m.read(k,600,confirmed=True)
    if hub_enabled and (not bars or m.now()-bars[-1]["end"]>m.INTERVALS[k.interval]*1000+90000 or bars[-1]["end"]>m.now()):
        raise HTTPException(503,"stale closed bars")
    return detect(bars)


@app.get(prefix+"/patterns")
def patterns(k:Key):
    return scan(m.read(k,600,confirmed=True))


@app.get(prefix+"/divergences")
def divergences(k:Key):
    return list(divergence(m.read(k,600,confirmed=True)))


@app.get(prefix+"/heatmap")
def heatmap(k:Key):
    return [{"symbol":s,"interval":i,**score(i,indicators(m.read(
        k._replace(symbol=s,interval=i),300,confirmed=True)))} for s in SYMBOLS for i in m.INTERVALS]


@app.get(prefix+"/oi")
def open_interest(k:Key):
    return observations(k,"oi")|{"error":errors.get(f"{k.exchange}/perp/{k.symbol}/oi")}


@app.get(prefix+"/funding")
def funding(k:Key):
    return observations(k,"funding")|{"error":errors.get(f"{k.exchange}/perp/{k.symbol}/funding")}


@app.get(prefix+"/data-quality")
def quality(k:Key):
    data = m.read(k,3000,confirmed=True)
    latest = data[-1]["end"] if data else None
    return {"source":k,"count":len(data),"first":data[0]["time"] if data else None,
            "latest":latest,"stale":latest is None or m.now()-latest>m.INTERVALS[k.interval]*1000+60000,
            "gaps":m.gaps(data),"error":errors.get("/".join(k))}


@app.post(prefix+"/refresh")
async def refresh_api(k:Key):
    try:
        return {"received":len(await refresh(k))}
    except RuntimeError as exc:
        raise HTTPException(502,str(exc)) from exc


class Range(BaseModel):
    start:int = Field(ge=1577836800000)
    end:int = Field(gt=1577836800000,le=2**63-1)


class Replay(Range):
    initial:float = Field(default=10000,gt=0,le=1e9)
    fee_bps:float = Field(default=10,ge=0,le=1000)
    slip_bps:float = Field(default=5,ge=0,le=1000)


def public(job):
    return {k:v for k,v in job.items() if k!="task"}


def submit(work):
    ident = uuid.uuid4().hex
    job = jobs[ident] = {"id":ident,"status":"running","processed":0,"started":m.now()}
    async def run():
        try:
            job["result"] = await work(job)
            job["status"] = "done"
        except asyncio.CancelledError:
            job["status"] = "cancelled"
            raise
        except Exception as exc:
            job.update(status="failed",error=str(exc))
            LOG.warning("Job %s failed: %s",ident,exc)
        finally:
            job["finished"] = m.now()
    job["task"] = asyncio.create_task(run())
    return public(job)


@app.post(prefix+"/absorption/run")
async def run_absorption():
    if any(j.get("type")=="absorption" and j["status"]=="running" for j in jobs.values()):
        raise HTTPException(409,"吸收研究任务正在运行")
    async def work(job):
        import sys
        source = ABSORPTION_ROOT/"study-v2.json"
        target = ABSORPTION_ROOT/"study-complete.json"
        async def run(module,*paths):
            process = await asyncio.create_subprocess_exec(
                sys.executable,"-m",module,*(str(p) for p in paths),
                stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT)
            try:
                output,_ = await process.communicate()
            except asyncio.CancelledError:
                if process.returncode is None:
                    process.terminate()
                    await process.wait()
                raise
            detail = output.decode(errors="replace").strip()
            if process.returncode:
                raise RuntimeError(detail or "研究任务失败")
            return detail
        job["phase"]="historical_scan"
        base = await run("top_bottom.absorption_study",source)
        job["phase"]="official_oi_and_spot_ablation"
        context = await run("top_bottom.absorption_enrich",source,target)
        job["phase"]="report_ready"
        return {"report":"/api/tb/absorption/study","summary":base+"\n"+context}
    result = submit(work)
    jobs[result["id"]]["type"]="absorption"
    return result


@app.post(prefix+"/history/download")
async def history(k:Key, span:Range):
    if not span.start<span.end<=m.now():
        raise HTTPException(422,"日期范围无效")
    async def work(job):
        cursor = span.end
        while cursor > span.start:
            page = await refresh(k,300 if k.exchange=="okx" else 1000,cursor)
            if not page:
                break
            oldest = page[0][4]
            if oldest>=cursor:
                raise ValueError("分页未向过去推进")
            cursor = oldest
            job["processed"] += sum(span.start<=r[4]<span.end and r[14] for r in page)
            job["cursor"] = cursor
        return {"confirmed_in_requested_range":job["processed"],"reached_start":cursor<=span.start}
    return submit(work)


@app.post(prefix+"/history/repair")
async def repair(k:Key):
    async def work(job):
        missing = m.gaps(m.read(k,3000,confirmed=True))
        for gap in missing:
            cursor = gap["until"]
            while cursor>gap["from"]:
                width = m.INTERVALS[k.interval]*1000
                limit = min(300 if k.exchange=="okx" else 1000,
                            (cursor-gap["from"]+width-1)//width)
                page = await refresh(k,limit,cursor)
                if not page or page[0][4]>=cursor:
                    break
                cursor = page[0][4]
                job["processed"] += sum(gap["from"]<=r[4]<gap["until"] and r[14] for r in page)
        return {"examined":len(missing),"remaining":m.gaps(m.read(k,3000,confirmed=True))}
    return submit(work)


@app.post(prefix+"/backtest/run")
async def replay(k:Key, p:Replay):
    if k.market!="spot" or p.start>=p.end:
        raise HTTPException(422,"基线策略只支持现货，且开始时间必须早于结束时间")
    async def work(job):
        bars = m.read(k,100001,p.end,True,p.start)
        if len(bars)>100000:
            raise ValueError("单次回测上限 100000 根 K 线")
        job["processed"] = len(bars)
        result = await asyncio.to_thread(backtest,bars,p.model_dump())
        with m.connection() as db:
            db.execute("INSERT INTO reports VALUES(?,?,?,?)",
                       (job["id"],m.now(),json.dumps({"key":k,**p.model_dump()}),json.dumps(result)))
        return result
    return submit(work)


@app.get(prefix+"/jobs/{ident}")
@app.get(prefix+"/backtest/{ident}")
async def job_status(ident:str):
    if ident in jobs:
        return public(jobs[ident])
    with m.connection() as db:
        row = db.execute("SELECT result FROM reports WHERE id=?",(ident,)).fetchone()
    if not row:
        raise HTTPException(404,"任务不存在")
    return {"id":ident,"status":"done","result":json.loads(row["result"])}


@app.post(prefix+"/jobs/{ident}/cancel")
async def cancel(ident:str):
    if ident not in jobs:
        raise HTTPException(404,"任务不存在")
    job = jobs[ident]
    if not job["task"].done():
        job["task"].cancel()
        await asyncio.gather(job["task"],return_exceptions=True)
        job["status"] = "cancelled"
    return public(job)


def csv_response(rows,name):
    if not rows:
        raise HTTPException(404,"没有可导出的记录")
    out = io.StringIO()
    writer = csv.DictWriter(out,fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return Response(out.getvalue().encode("utf-8-sig"),media_type="text/csv",
                    headers={"Content-Disposition":f"attachment; filename={name}.csv"})


@app.get(prefix+"/export")
def export(k:Key):
    return csv_response(m.read(k,10000,confirmed=True),"cesh-klines")


@app.get(prefix+"/backtest/{ident}/export")
async def report_export(ident:str):
    job = await job_status(ident)
    return csv_response(job.get("result",{}).get("trades",[]),"cesh-trades")


@app.websocket("/ws/tb/market")
async def local_market(socket:WebSocket):
    if not local_origin(socket.headers.get("host"),socket.headers.get("origin")):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            await socket.send_json({s: m.read(m.Key("okx","spot",s,"1m"),1) for s in SYMBOLS})
            await asyncio.sleep(2)
    except (WebSocketDisconnect,RuntimeError):
        pass


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/chart.js")
def chart_lib():
    return FileResponse(Path(__file__).with_name("node_modules") /
                        "lightweight-charts/dist/lightweight-charts.standalone.production.js",
                        media_type="text/javascript")
