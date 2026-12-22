"""Public perpetual snapshots preserving quantity and notional units."""
import asyncio
import json
import math

from . import market as m


def number(data,name):
    raw = data.get(name)
    if raw in (None,""):
        return None
    value = float(raw)
    return value if math.isfinite(value) else None


def integer(data,name):
    return int(data[name]) if data.get(name) not in (None,"") else None


async def snapshot(http,k):
    inst = k.instrument
    async def query(url,params):
        r = await http.get(url,params=params)
        r.raise_for_status()
        d = r.json()
        if k.exchange=="okx":
            if d.get("code")!="0" or not d.get("data"):
                raise ValueError("OKX response unavailable")
            return d["data"][0]
        if "code" in d:
            raise ValueError("Binance response unavailable")
        return d

    if k.exchange=="okx":
        root = "https://www.okx.com/api/v5/"
        oi, funding = await asyncio.gather(
            query(root+"public/open-interest",{"instType":"SWAP","instId":inst}),
            query(root+"public/funding-rate",{"instId":inst}),
            return_exceptions=True)
    else:
        root = "https://fapi.binance.com/fapi/v1/"
        oi, funding = await asyncio.gather(
            query(root+"openInterest",{"symbol":inst}),
            query(root+"premiumIndex",{"symbol":inst}),
            return_exceptions=True)
    received = m.now()
    output = []
    for kind,data in (("oi",oi),("funding",funding)):
        if isinstance(data,Exception):
            output.append((kind,str(data)))
            continue
        if kind=="oi":
            normalized = (dict(contracts=number(data,"oi"),base_amount=number(data,"oiCcy"),
                               usd_notional=number(data,"oiUsd"),source_time=integer(data,"ts"))
                          if k.exchange=="okx" else
                          dict(contracts=None,base_amount=number(data,"openInterest"),
                               usd_notional=None,source_time=integer(data,"time")))
        else:
            normalized = (dict(rate=number(data,"fundingRate"),settlement=integer(data,"fundingTime"),
                              next_settlement=integer(data,"nextFundingTime"),
                              source_time=integer(data,"ts"))
                          if k.exchange=="okx" else
                          dict(rate=number(data,"lastFundingRate"),settlement=None,
                               next_settlement=integer(data,"nextFundingTime"),
                               source_time=integer(data,"time"),mark=number(data,"markPrice"),
                               index=number(data,"indexPrice")))
        with m.connection() as db:
            db.execute("INSERT OR IGNORE INTO derivative_snapshots VALUES(?,?,?,?,?,?)",
                       (k.exchange,k.symbol,kind,received,json.dumps(normalized),json.dumps(data)))
        output.append((kind,None))
    return output


def observations(k,kind,limit=120):
    if k.market!="perp":
        return {"available":False,"reason":"现货市场无合约快照","observations":[]}
    with m.connection() as db:
        rows = db.execute("""SELECT received,value FROM derivative_snapshots
            WHERE exchange=? AND symbol=? AND kind=? ORDER BY received DESC LIMIT ?""",
            (k.exchange,k.symbol,kind,limit))
        data = [json.loads(row["value"])|{"received":row["received"]} for row in rows]
    return {"available":bool(data),"observations":data,
            "reason":None if data else "尚无可用交易所快照"}
