import hashlib
import json
from sqlalchemy import text
from cesh.records import register,raw,snapshot
from cesh.storage import ROOT,path,engine,insert,rows,now
from .catalog import POOLS
from .parsing import address,decode,Unsupported

def compact(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"))

class Repository:
    def __init__(self,testing=False):
        if testing and (path()==(ROOT/"data"/"cesh.sqlite3").resolve() or "TEST" not in path().name):
            raise ValueError("TEST repository requires isolated TEST database")
        self.testing=testing
        self.engine=engine()

    def job(self,db,f,start):
        result=rows(db,"SELECT id FROM collection_jobs WHERE name=:name",name=f.key)
        if result: return result[0]["id"]
        return insert(db,"collection_jobs",name=f.key,source=f.source,endpoint=f.url,asset=f.market,
                      cadence_seconds=f.cadence,starts_at=start)

    def pool(self,db,f,x):
        chain=POOLS[f.market][1]
        contracts=[]
        for leg in ("baseToken","quoteToken"):
            token=x[leg]
            register(db,chain,token["address"],token["symbol"],token.get("name"))
            contracts.append(rows(db,"""SELECT t.id,c.id chain FROM token_contracts t JOIN chains c ON t.chain_id=c.id
              WHERE c.chain_id=:chain AND t.address=:a""",chain=chain,a=address(f.market,token["address"]))[0])
        venue=self.venue(db,x["dexId"],"DEX")
        args=dict(chain_id=contracts[0]["chain"],address=address(f.market,x["pairAddress"]))
        found=rows(db,"SELECT * FROM dex_pools WHERE chain_id=:chain_id AND address=:address",**args)
        if found:
            if (found[0]["contract0"],found[0]["contract1"])!=(contracts[0]["id"],contracts[1]["id"]):
                raise ValueError("pool assets changed; needs review")
            return found[0]["id"]
        return insert(db,"dex_pools",**args,contract0=contracts[0]["id"],contract1=contracts[1]["id"],exchange_id=venue)

    def venue(self,db,name,kind):
        db.execute(text("INSERT INTO exchanges(name,kind) SELECT :n,:k WHERE NOT EXISTS(SELECT 1 FROM exchanges WHERE name=:n)"),dict(n=name,k=kind))
        return rows(db,"SELECT id FROM exchanges WHERE name=:n",n=name)[0]["id"]

    def market(self,db,f,v):
        if f.source not in ("BinanceSpot","BinanceUSD","OKX"): return None
        venue=self.venue(db,"OKX" if f.source=="OKX" else "Binance","CEX")
        product=v.get("instType") or ("PERPETUAL" if f.source=="BinanceUSD" else "SPOT")
        if f.kind=="instruments":
            base=v.get("baseAsset") or v.get("baseCcy") or (v.get("uly") or v.get("instFamily") or "").split("-")[0]
            quote=v.get("quoteAsset") or v.get("quoteCcy") or (v.get("uly") or v.get("instFamily") or "").split("-")[-1]
            if not base or not quote: raise ValueError("missing instrument identity")
            db.execute(text("""INSERT INTO trading_pairs(exchange_id,instrument,product,base_symbol,quote_symbol)
                VALUES(:e,:i,:p,:b,:q) ON CONFLICT(exchange_id,product,instrument) DO NOTHING"""),
                dict(e=venue,i=f.market,p=product,b=base,q=quote))
        if f.source=="OKX":
            product="SWAP" if f.market.endswith("SWAP") else "FUTURES" if f.market[-1].isdigit() else "SPOT"
        result=rows(db,"SELECT id FROM trading_pairs WHERE exchange_id=:e AND instrument=:i AND product=:p",e=venue,i=f.market,p=product)
        return result[0]["id"] if result else None

    def write(self,f,start,received,payload,request,error=None):
        items=[]
        outcome="ok"
        if error: outcome="failed"
        else:
            try: items=decode(f,payload)
            except Unsupported as exc: outcome,error="unsupported",str(exc)
            except Exception as exc: outcome,error="failed",str(exc)
        with self.engine.begin() as db:
            db.exec_driver_sql("BEGIN IMMEDIATE")
            job=self.job(db,f,start)
            stamp=items[0] if len(items)==1 else {}
            rid=raw(db,payload,source=f.source,endpoint=request,asset=f.market,event_time=stamp.get("event_time"),
                    source_time=stamp.get("source_time"),received_at=received,job_id=job,status="TEST" if self.testing else "observed" if outcome=="ok" else "error")
            dup=0
            try:
                with db.begin_nested():
                    for item in items:
                        v=item["values"]
                        pid=self.pool(db,f,v) if f.source=="DEXScreener" else None
                        pair=self.market(db,f,v)
                        market=(POOLS[f.market][1]+"/"+POOLS[f.market][2]) if f.market in POOLS and not f.source.startswith("RPC") else f.source+"/"+f.market
                        asset=f.source+"/"+f.market if pair else None
                        if pid: asset=POOLS[f.market][1]+"/"+address(f.market,v["baseToken"]["address"])
                        if f.source=="GeckoTerminal" and f.kind=="pool": asset=POOLS[f.market][1]+"/"+v["base_token"]
                        if f.source.startswith("RPC"): asset=POOLS[f.market][1]+("/"+str(f.body["params"][0]) if f.body["params"] else "")
                        # A timestamp-free snapshot is a new observation in each scheduled bucket.
                        anchor=item["event_time"] if item["event_time"] is not None else received//(f.cadence*1000000)
                        key=hashlib.sha256(compact([anchor,v,item["mode"]]).encode()).hexdigest()
                        exists=rows(db,"SELECT id FROM feed_observations WHERE job_id=:j AND fact_key=:k",j=job,k=key)
                        if exists:
                            dup+=1
                            continue
                        insert(db,"feed_observations",job_id=job,raw_id=rid,asset_id=asset,market_id=market,kind=f.kind,
                            event_time=item["event_time"],source_time=item["source_time"],received_at=received,recorded_at=now(),
                            data_status="TEST" if self.testing else item["mode"],values_json=compact(v),fact_key=key,pool_id=pid,pair_id=pair)
                        if pid:
                            liq=v.get("liquidity") or {}
                            snapshot(db,"dex_pool_snapshots",pid,rid,"reserve0=base,reserve1=quote,liquidity_usd=USD",
                                     dict(reserve0=liq.get("base"),reserve1=liq.get("quote"),liquidity_usd=liq.get("usd")))
            except (ValueError,KeyError) as exc:
                outcome,error,dup="failed",str(exc),0
            insert(db,"feed_attempts",job_id=job,raw_id=rid,started_at=start,received_at=received,request=request,
                   outcome=outcome,detail=error,items=len(items) if outcome=="ok" else 0,duplicates=dup)
            insert(db,"collection_logs",job_id=job,recorded_at=received,status="success" if outcome=="ok" else "failed",detail=error)
        return outcome
