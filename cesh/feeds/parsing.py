"""Extract only source fields. Persist original response independently."""
import json
from decimal import Decimal
from .catalog import POOLS
from cesh.records import normalize

class Unsupported(ValueError):
    pass

def micros(value):
    return int(value)*1000 if value not in (None,"") else None

def fact(values,ts=None,source=None,mode="LIVE"):
    return dict(values=values,event_time=ts,source_time=source,mode=mode)

def candle(row,okx=False,gecko=False):
    ts=int(row[0])*(1000000 if gecko else 1000)
    keys=("open","high","low","close","volume")
    values=dict(zip(keys,row[1:6],strict=True))
    if okx: values["confirmed"]=row[8]
    if not okx and not gecko: values.update(close_time_ms=row[6],trade_count=row[8])
    return fact(values,ts,None,"HISTORICAL")

def binance(f,d):
    if isinstance(d,dict) and "code" in d: raise ValueError(str(d)[:200])
    if f.kind=="instruments":
        return [fact(x) for x in d["symbols"] if x["symbol"]==f.market]
    if f.kind=="bars": return [candle(x) for x in d]
    result=[]
    for x in d if isinstance(d,list) else [d]:
        if (x.get("symbol") or x.get("s") or f.market)!=f.market: raise ValueError("instrument mismatch")
        ts=micros(next((x[k] for k in ("E","closeTime","time","timestamp","fundingTime","T") if k in x),None))
        result.append(fact(x,ts,ts,"HISTORICAL" if f.kind in ("funding","taker","trades") else "LIVE"))
    return result

def okx(f,d):
    if d.get("code","0")!="0": raise ValueError(str(d)[:200])
    if d.get("arg",{}).get("instId",f.market)!=f.market: raise ValueError("WS instrument mismatch")
    if f.kind=="bars": return [candle(x,okx=True) for x in d["data"]]
    result=[]
    for x in d["data"]:
        if x.get("instId",f.market)!=f.market: raise ValueError("instrument mismatch")
        ts=micros(x.get("ts"))
        result.append(fact(x,ts,ts,"HISTORICAL" if f.kind=="trades" else "LIVE"))
    return result

def address(chain,value):
    return normalize("solana" if chain=="solana" else "evm",value)

def dex(f,d):
    _,_,pool,_,_=POOLS[f.market]
    result=[]
    for x in d.get("pairs") or []:
        if x["chainId"]!=f.market or address(f.market,x["pairAddress"])!=address(f.market,pool):
            raise ValueError("pool identity mismatch")
        values={k:x.get(k) for k in ("pairAddress","dexId","baseToken","quoteToken","pairCreatedAt","priceUsd","priceNative",
            "liquidity","fdv","marketCap","txns","volume")}
        result.append(fact(values))
    return result

def gecko(f,d):
    if "errors" in d: raise ValueError(str(d["errors"])[:200])
    x=d["data"]
    attr=x["attributes"]
    network,_,pool,_,_=POOLS[f.market]
    if f.kind=="bars": return [candle(r,gecko=True) for r in attr["ohlcv_list"]]
    if address(f.market,attr["address"])!=address(f.market,pool): raise ValueError("pool identity mismatch")
    values=dict(attr)
    for leg in ("base_token","quote_token"):
        network_id,token=x["relationships"][leg]["data"]["id"].split("_",1)
        if network_id!=network: raise ValueError("network mismatch")
        values[leg]=address(f.market,token)
    return [fact(values)]

def rpc(f,d):
    if d.get("error"):
        error=d["error"]
        if error.get("code")==-32601: raise Unsupported(str(error))
        raise ValueError(str(error)[:200])
    value=d["result"]
    if value is None or value=="0x" or isinstance(value,dict) and "value" in value and value["value"] is None:
        raise ValueError("RPC object absent")
    if f.kind=="network":
        expected={"solana":"5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d","ethereum":"0x1","bsc":"0x38","base":"0x2105"}
        if value!=expected[f.market]: raise ValueError("mainnet mismatch")
    return [fact({"method":f.body["method"],"params":f.body["params"],"result":value},
                 mode="HISTORICAL" if f.kind=="historic_state" else "LIVE")]

def validate(f,items):
    if not items: raise ValueError("empty response; trading activity unknown")
    for item in items:
        values=item["values"]
        if not values: raise ValueError("empty fields")
        for key in ("open","high","low","close","price","priceUsd","volume"):
            val=values.get(key)
            if val is not None and not isinstance(val,dict):
                n=Decimal(str(val))
                if not n.is_finite() or n<0: raise ValueError("invalid "+key)
        if f.kind=="book" and not (values.get("bids") and values.get("asks")): raise ValueError("empty book")
    return items

def decode(f,payload):
    d=json.loads(payload,parse_float=str)
    parser={"BinanceSpot":binance,"BinanceUSD":binance,"OKX":okx,"DEXScreener":dex,"GeckoTerminal":gecko}.get(f.source,rpc)
    return validate(f,parser(f,d))
