"""Local price alerts and optional evidence-only model analysis."""
import json
import os
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import market as m
from .research import indicators, score

router = APIRouter(prefix="/api/tb")


class Alert(BaseModel):
    exchange:m.Exchange
    market:m.Market
    symbol:m.Symbol
    direction:Literal["above","below"]
    price:float = Field(gt=0,le=1e12)


@router.post("/alerts")
def add_alert(rule:Alert):
    with m.connection() as db:
        cur = db.execute("""INSERT INTO alert_rules(exchange,market,symbol,direction,price,created)
            VALUES(?,?,?,?,?,?)""",(rule.exchange,rule.market,rule.symbol,rule.direction,rule.price,m.now()))
        return {"id":cur.lastrowid}


@router.get("/alerts")
def alerts():
    with m.connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM alert_rules ORDER BY id DESC LIMIT 200")]


def observe_alerts():
    with m.connection() as db:
        active = list(db.execute("SELECT * FROM alert_rules WHERE triggered IS NULL"))
    cache = {}
    for rule in active:
        key = m.Key(rule["exchange"],rule["market"],rule["symbol"],"1m")
        if key not in cache:
            cache[key] = m.read(key,1,confirmed=True)
        if not cache[key]:
            continue
        b = cache[key][0]
        if b["end"]<=rule["created"] or m.now()-b["end"]>120000:
            continue
        p = b["close"]
        match = p>=rule["price"] if rule["direction"]=="above" else p<=rule["price"]
        if match:
            with m.connection() as db:
                db.execute("UPDATE alert_rules SET triggered=?, observed=? WHERE id=? AND triggered IS NULL",
                           (b["end"],p,rule["id"]))


class AIQuery(BaseModel):
    exchange:m.Exchange = "okx"
    market:m.Market = "spot"


def ai_config():
    base = os.environ.get("CESH_TB_AI_BASE_URL","").rstrip("/")
    model = os.environ.get("CESH_TB_AI_MODEL","")
    if not base or not model:
        raise HTTPException(409,"请在服务进程环境中设置 CESH_TB_AI_BASE_URL 和 CESH_TB_AI_MODEL")
    token = os.environ.get("CESH_TB_AI_KEY")
    return base,model,{"Authorization":"Bearer "+token} if token else {}


@router.get("/ai/status")
def ai_status():
    return {"configured":bool(os.environ.get("CESH_TB_AI_BASE_URL") and os.environ.get("CESH_TB_AI_MODEL")),
            "model":os.environ.get("CESH_TB_AI_MODEL")}


async def model_request(evidence):
    base,model,headers = ai_config()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            result = await client.post(base+"/chat/completions",headers=headers,json={
                "model":model,"temperature":0.2,"max_tokens":1000,
                "messages":[{"role":"system","content":"你是中文量化研究报告助手。仅使用所给数据。指出截止时间、来源、覆盖率、支持与反向证据、不确定性、失效条件和后续观察。缺失保持缺失。评分不是概率。"},
                            {"role":"user","content":json.dumps(evidence,ensure_ascii=False)}]})
            result.raise_for_status()
            return result.json()["choices"][0]["message"]["content"]
    except (httpx.HTTPError,KeyError,ValueError,IndexError) as exc:
        status = getattr(getattr(exc,"response",None),"status_code",None)
        raise HTTPException(502,f"模型请求失败（{status or type(exc).__name__}）") from exc


@router.post("/ai/test")
async def test_model():
    return {"response":await model_request({"task":"连接测试，请仅回复 OK"})}


@router.post("/ai/analyze")
async def analyze(selection:AIQuery):
    evidence = {}
    for symbol in ("BTCUSDT","ETHUSDT"):
        periods = {}
        for interval in m.INTERVALS:
            b = m.read(m.Key(selection.exchange,selection.market,symbol,interval),300,confirmed=True)
            series = indicators(b)
            if not b:
                continue
            periods[interval] = {"cutoff":b[-1]["end"],"close":b[-1]["close"],"stats":series[-1],
                                 "score":score(interval,series),"gap_count":len(m.gaps(b))}
        evidence[symbol] = periods
    if not any(evidence.values()):
        raise HTTPException(409,"所选市场暂无已收线数据")
    evidence["source"] = selection.model_dump()
    return {"evidence":evidence,"report":await model_request(evidence)}
