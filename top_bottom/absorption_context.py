"""Timestamped Binance OI and spot taker flow for a bounded replay window."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from uuid import uuid4

from cesh.feeds.catalog import Feed, query
from cesh.feeds.network import fetch

from .absorption_archive import EVENT, ROOT, SYMBOLS

OI_WIDTH = 300000
MINUTE = 60000


def _rest(symbol,kind,from_time,end):
    spot=kind=="spot"
    if spot:
        host,path="https://data-api.binance.vision","/api/v3/klines"
        params={"interval":"1m","limit":1000}
    else:
        host,path="https://fapi.binance.com","/futures/data/openInterestHist"
        params={"period":"5m","limit":500}
    url=query(host,path,symbol=symbol,startTime=from_time,endTime=end,**params)
    body,error,_=fetch(Feed("BinanceSpot" if spot else "BinanceUSD",symbol,kind,url,60),url)
    if error or not body:
        return {"url":url,"error":error or "empty response"}
    try:
        rows=json.loads(body)
        if not isinstance(rows,list) or not rows:
            return {"url":url,"error":"non-list or empty response"}
        if spot:
            values=[{"open":int(x[0]),"available":int(x[6])+1,
                     "delta":2*float(x[9])-float(x[5])} for x in rows]
        else:
            # The feed exposes observation time, not historical delivery time.
            # Allow a full publication interval before using the point in replay.
            values=[{"observed":int(x["timestamp"]),"available":int(x["timestamp"])+OI_WIDTH,
                     "quantity":float(x["sumOpenInterest"]),"notional":float(x["sumOpenInterestValue"])}
                    for x in rows if x.get("symbol")==symbol]
        return {"url":url,"response_sha256":hashlib.sha256(body).hexdigest(),"rows":values}
    except (ValueError,KeyError,TypeError,IndexError) as exc:
        return {"url":url,"error":str(exc)}


def refresh():
    ROOT.mkdir(parents=True,exist_ok=True)
    entries=[(s,k,EVENT-180*MINUTE,EVENT+240*MINUTE) for s in SYMBOLS for k in ("oi","spot")]
    with ThreadPoolExecutor(4) as pool:
        report={f"{s}/{k}":r for (s,k,_,_),r in zip(entries,pool.map(lambda v:_rest(*v),entries))}
    path=ROOT/"golden-context.json"
    tmp=path.with_suffix("."+uuid4().hex+".tmp")
    tmp.write_text(json.dumps(report,indent=2),encoding="utf8")
    os.replace(tmp,path)
    return report


def snapshot(report,symbol,available):
    oi=[r for r in report.get(symbol+"/oi",{}).get("rows",[]) if r["available"]<=available]
    spot=next((r for r in report.get(symbol+"/spot",{}).get("rows",[]) if r["available"]==available),None)
    point,fraction=None,None
    if oi:
        point=oi[-1]
        if available-point["available"]>OI_WIDTH:
            point=None
        elif len(oi)>=2 and oi[-2]["quantity"]>0 and point["observed"]-oi[-2]["observed"]==OI_WIDTH:
            fraction=point["quantity"]/oi[-2]["quantity"]-1
    return {"oi":point,"oi_change":fraction,"spot":spot}


if __name__=="__main__":
    print({k:len(v.get("rows",[])) for k,v in refresh().items()})
