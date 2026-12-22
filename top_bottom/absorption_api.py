"""Local research routes and explicitly unverified golden reference data."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
import json
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse

from . import market
from .absorption import MINUTE, Market, Settings, evaluate
from .absorption_archive import EVENT, ROOT, SYMBOLS, download, load, refresh_event
from .absorption_study import EMBARGO, outcomes
from .absorption_context import refresh as refresh_context, snapshot

router=APIRouter()
REFERENCE={
    "BTCUSDT":{"open":42581.70,"high":42581.80,"low":42488.80,"close":42565.60,"volume":1474.009,
               "buy":436.059,"trades":17451,"previous_time":1797438960000,"previous_low":42522.00,"neckline":43126.00},
    "ETHUSDT":{"open":1315.01,"high":1315.46,"low":1313.78,"close":1315.34,"volume":4896.34,
               "buy":2191.553,"previous_time":1797438900000,"previous_low":1303.73,"neckline":1325.42},
}


@lru_cache(maxsize=4)
def _frames(stamp, token):
    # 18 weeks of closed minute observations warm the weekly RSI without synthesizing candles.
    return tuple(load(s,stamp-19*10080*MINUTE,stamp+1442*MINUTE) for s in SYMBOLS)


def replay(stamp,settings=Settings()):
    token=tuple((p.name,p.stat().st_mtime_ns) for p in sorted([*ROOT.glob("*.sha256"),*ROOT.glob("*golden-rest.json")]))
    frames=_frames(stamp,token)
    markets={s:Market(f,s) for s,f in zip(SYMBOLS,frames) if not f.empty}
    context_path=ROOT/"golden-context.json"
    context_report=json.loads(context_path.read_text(encoding="utf8")) if context_path.exists() else {}
    context={symbol:snapshot(context_report,symbol,stamp+MINUTE) for symbol in SYMBOLS}
    output={"event_open":stamp,"event_available":stamp+MINUTE,"timezone":"Asia/Shanghai",
            "exchange":"binance","market":"perp","symbols":{}}
    for symbol in SYMBOLS:
        data=markets.get(symbol)
        peer=markets.get(SYMBOLS[1] if symbol==SYMBOLS[0] else SYMBOLS[0])
        i=data.index(stamp) if data else None
        reference=REFERENCE.get(symbol) if stamp==EVENT else None
        row={"verified":i is not None,"bars":[],"diagnostic":None,"reference":reference}
        row["context_series"]={k:[item for item in context_report.get(symbol+"/"+k,{}).get("rows",[])
                                  if stamp-180*MINUTE<=item["available"]<=stamp+1441*MINUTE]
                               for k in ("oi","spot")}
        if i is None:
            row["diagnostic"]="Binance USD-M archive and official REST cache do not contain the requested minute."
            if reference:
                width=reference["high"]-reference["low"]
                row["reference_diagnostics"]={
                    "lower_wick_ratio":(min(reference["open"],reference["close"])-reference["low"])/width,
                    "close_location":(reference["close"]-reference["low"])/width,
                    "sell_ratio":1-reference["buy"]/reference["volume"],
                    "sweep_given_reference_level":reference["low"]<reference["previous_low"],
                    "reclaim_given_reference_level":reference["close"]>reference["previous_low"],
                    "delta":2*reference["buy"]-reference["volume"]}
        else:
            rows=data.bars(stamp-180*MINUTE,stamp+1441*MINUTE)
            current=data.bars(stamp,stamp+MINUTE)[0]
            row.update(bars=rows,actual=current,
                       bottom=evaluate(data,peer,i,"bottom",settings,context=context),
                       top=evaluate(data,peer,i,"top",settings,context=context),
                       outcome={"bottom":outcomes(data,i,"bottom"),"top":outcomes(data,i,"top")})
            if reference:
                pivot=data.index(reference["previous_time"])
                if pivot is not None:
                    audit=evaluate(data,peer,i,"bottom",pivot=pivot,context=context)
                    audit["reference_bar_is_confirmed_swing"]=bool(pivot in data.pivots["bottom"] and pivot+3<=i)
                    audit["mode"]="diagnostic reference-time anchor, independent from default strategy"
                    row["reference_anchor_audit"]=audit
                row["reference_checks"]={k:{"reference":v,"actual":current[k],
                                           "difference":current[k]-v}
                                         for k,v in reference.items() if k in current}
        output["symbols"][symbol]=row
    output["verified"]=all(x["verified"] for x in output["symbols"].values())
    output["oi_status"]="AVAILABLE" if all(x["oi"] for x in context.values()) else "UNKNOWN"
    output["spot_cvd_status"]="AVAILABLE" if all(x["spot"] for x in context.values()) else "UNKNOWN"
    return output


@router.get("/absorption")
def page():
    return FileResponse(market.ROOT/"absorption.html")


@router.get("/api/tb/absorption/replay")
def replay_api(time:int=Query(EVENT,ge=1577836800000,le=4102444800000),
               lookback:int=Query(180,ge=30,le=480), min_separation:int=Query(10,ge=4,le=120),
               min_sweep_atr:float=Query(0,ge=0,le=5), pivot_policy:Literal["recent","extreme"]="recent"):
    if time%MINUTE:
        raise HTTPException(422,"K 线开盘时间必须是 UTC 整分钟")
    if lookback not in (30,60,120,180,240,480) or min_separation>=lookback:
        raise HTTPException(422,"选择支持的搜索窗口，且最小间隔应小于窗口")
    return replay(time,Settings(lookback=lookback,min_separation=min_separation,
                               min_sweep_atr=min_sweep_atr,pivot_policy=pivot_policy))


@router.post("/api/tb/absorption/fetch-golden")
def golden_fetch():
    stamp=datetime.fromtimestamp(EVENT/1000,timezone.utc).date().isoformat()
    with httpx.Client(timeout=10) as client, ThreadPoolExecutor(2) as pool:
        status=list(pool.map(lambda s:download(client,s,"daily",stamp,refresh=True),SYMBOLS))
    with ThreadPoolExecutor(2) as pool:
        status.extend(pool.map(refresh_event,SYMBOLS))
    refresh_context()
    return {"sources":status,"replay":replay(EVENT)}


def study_path():
    complete=ROOT/"study-complete.json"
    return complete if complete.exists() else ROOT/"study-v2.json"


@router.get("/api/tb/absorption/study")
def study():
    path=study_path()
    if not path.is_file():
        raise HTTPException(404,"历史扫描尚未生成结果")
    return FileResponse(path,media_type="application/json")


@router.get("/api/tb/absorption/export")
def export():
    path=study_path()
    if not path.is_file():
        raise HTTPException(404,"历史扫描尚未生成结果")
    return FileResponse(path,media_type="application/json",filename="CESH-B01-T01-study.json")


@router.get("/api/tb/absorption/similar")
def similar(time:int=Query(EVENT,ge=1577836800000,le=4102444800000),side:str="bottom"):
    if side not in ("bottom","top"):
        raise HTTPException(422,"无效方向")
    current=replay(time)
    if not current["verified"]:
        raise HTTPException(409,"相似度需要目标分钟的双标的已核验行情")
    if not study_path().exists():
        raise HTTPException(404,"历史扫描尚未生成结果")
    report=json.loads(study_path().read_text(encoding="utf8"))
    keys=("wick_ratio","pressure","close_location","volume_ratio")
    matches=[]
    for result in report["results"]:
        if result["side"]!=side:
            continue
        target=current["symbols"][result["symbol"]][side]["features"]
        events=[e for e in result.get("events",[]) if "features" in e] or result["examples"]
        for example in events:
            f=example["features"]
            if abs(f["open_time"]-time)<=EMBARGO or f["open_time"]>=time or any(
                f[k] is None or target[k] is None for k in keys):
                continue
            distance=sum(((f[k]-target[k])/(5 if k=="volume_ratio" else 1))**2 for k in keys)**.5
            matches.append({"symbol":result["symbol"],"time":f["open_time"],"distance":distance})
    return {"basis":"saved historical default signals before target; wick, pressure, close location and scaled volume ratio",
            "matches":sorted(matches,key=lambda r:r["distance"])[:20]}
