"""Verified Binance USD-M public archive cache, independent of SQLite."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import hashlib
import io
import os
from pathlib import Path
import time
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parent / "state" / "absorption"
BASE = "https://data.binance.vision/data/futures/um"
SYMBOLS = ("BTCUSDT","ETHUSDT")
COLUMNS = ["time","open","high","low","close","volume","close_time","quote","trades","buy","buy_quote","ignore"]
EVENT = 1797445080000


def download(client, symbol, period, stamp, refresh=False, dataset="klines"):
    name = f"{symbol}-1m-{stamp}.zip" if dataset=="klines" else f"{symbol}-{dataset}-{stamp}.zip"
    path = f"klines/{symbol}/1m" if dataset=="klines" else f"{dataset}/{symbol}"
    url = f"{BASE}/{period}/{path}/{name}"
    ROOT.mkdir(parents=True,exist_ok=True)
    target = ROOT / name
    checksum = target.with_suffix(".sha256")
    for attempt in range(3):
        try:
            if not refresh and target.exists() and checksum.exists():
                if hashlib.sha256(target.read_bytes()).hexdigest() == checksum.read_text().strip():
                    return {"file":name,"status":"verified","sha256":checksum.read_text().strip(),"url":url}
            result = client.get(url)
            result.raise_for_status()
            verified = client.get(url+".CHECKSUM")
            verified.raise_for_status()
            digest = hashlib.sha256(result.content).hexdigest()
            if digest != verified.text.split()[0].lower():
                raise ValueError("SHA256 mismatch")
            with ZipFile(io.BytesIO(result.content)) as archive:
                if len(archive.namelist())!=1 or archive.testzip():
                    raise ValueError("invalid ZIP")
            temporary = target.with_suffix("."+uuid4().hex+".tmp")
            try:
                temporary.write_bytes(result.content)
                os.replace(temporary,target)
                checksum.write_text(digest)
            finally:
                temporary.unlink(missing_ok=True)
            return {"file":name,"status":"verified","sha256":digest,"url":url}
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (403,404):
                return {"file":name,"status":f"HTTP {exc.response.status_code}","url":str(exc.request.url)}
            error = str(exc)
        except (httpx.HTTPError,ValueError,OSError) as exc:
            error = str(exc)
        time.sleep(2**attempt)
    return {"file":name,"status":error,"url":url}


def periods(start,end):
    day = start.replace(day=1)
    last = end.replace(day=1)
    while day<last:
        yield "monthly",day.strftime("%Y-%m")
        day = (day.replace(day=28)+timedelta(days=4)).replace(day=1)
    day=max(day,start)
    while day<=end:
        yield "daily",day.isoformat()
        day+=timedelta(days=1)


def archive_files(symbol):
    paths = sorted(ROOT.glob(f"{symbol}-1m-*.zip"))
    months = {p.stem[-7:] for p in paths if len(p.stem.split("-"))==4}
    return [p for p in paths if len(p.stem.split("-"))==4 or p.stem[-10:-3] not in months]


def refresh_event(symbol):
    """Download recent closed Binance futures candles using CESH's TLS transport."""
    import csv
    import json
    from datetime import datetime, timezone
    from cesh.feeds.catalog import Feed, query
    from cesh.feeds.network import fetch
    ROOT.mkdir(parents=True,exist_ok=True)
    now=int(time.time()*1000)//60000*60000
    event_day=EVENT//86400000*86400000
    end=min(now,EVENT+1442*60000)
    cursor=event_day
    rows=[]
    requests=[]
    while cursor<end:
        url=query("https://fapi.binance.com","/fapi/v1/klines",symbol=symbol,interval="1m",
                  startTime=cursor,endTime=end-1,limit=1000)
        payload,error,_=fetch(Feed("BinanceUSD",symbol,"bars",url,60),url)
        requests.append({"url":url,"status":error or "ok",
                         "response_sha256":hashlib.sha256(payload).hexdigest() if payload else None})
        if error or not payload:
            break
        batch=json.loads(payload)
        if not isinstance(batch,list) or not batch:
            break
        if any(int(r[0])<cursor or int(r[6])!=int(r[0])+59999 or int(r[6])>=end for r in batch):
            raise ValueError("Invalid official REST candle range")
        rows.extend(batch)
        cursor=int(batch[-1][0])+60000
    if rows:
        buffer=io.StringIO(newline="")
        writer=csv.writer(buffer)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
        body=buffer.getvalue().encode()
        path=ROOT/f"{symbol}-golden-rest.csv"
        tmp=path.with_suffix("."+uuid4().hex+".tmp")
        tmp.write_bytes(body)
        metadata={"symbol":symbol,"transport":"Binance official REST over TLS","rows":len(rows),
                  "start":int(rows[0][0]),"last":int(rows[-1][0]),"sha256":hashlib.sha256(body).hexdigest(),
                  "downloaded_at":datetime.now(timezone.utc).isoformat(),"requests":requests}
        # Keep a complete earlier cache if a transient upstream error truncated the latest pull.
        previous=path.with_suffix(".json")
        if not previous.exists() or int(rows[-1][0])>=json.loads(previous.read_text())["last"]:
            os.replace(tmp,path)
            previous.write_text(json.dumps(metadata,indent=2))
        else:
            tmp.unlink(missing_ok=True)
        return metadata
    return {"symbol":symbol,"rows":0,"requests":requests}


def load(symbol, start=None, end=None, exact_day=None):
    paths=archive_files(symbol) if exact_day is None else list(ROOT.glob(f"{symbol}-1m-{exact_day}.zip"))
    frames=[]
    for path in paths:
        stamp=path.stem.split("-")[2:]
        lower=pd.Timestamp("-".join(stamp),tz="UTC")
        upper=lower+(pd.offsets.MonthBegin() if len(stamp)==2 else pd.Timedelta(days=1))
        if (start is not None and upper.timestamp()*1000<=start) or (end is not None and lower.timestamp()*1000>=end):
            continue
        digest = path.with_suffix(".sha256")
        if not digest.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest.read_text().strip():
            raise ValueError(f"Unverified archive {path.name}")
        with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as stream:
            first=stream.readline()
            stream.seek(0)
            frame=pd.read_csv(stream,names=COLUMNS,skiprows=int(not first.split(b",")[0].isdigit()),
                              usecols=COLUMNS[:10])
        if ((frame.time % 60000 != 0) | (frame.close_time != frame.time+59999) |
            (frame.time < lower.timestamp()*1000) | (frame.time >= upper.timestamp()*1000)).any():
            raise ValueError(f"Invalid minute boundaries in {path.name}")
        if start is not None:
            frame=frame[frame.time>=start]
        if end is not None:
            frame=frame[frame.time<end]
        frames.append(frame)
    recent=ROOT/f"{symbol}-golden-rest.csv"
    if exact_day is None and recent.exists() and recent.with_suffix(".json").exists():
        import json
        meta=json.loads(recent.with_suffix(".json").read_text())
        if hashlib.sha256(recent.read_bytes()).hexdigest()!=meta["sha256"]:
            raise ValueError("REST candle cache digest mismatch")
        frame=pd.read_csv(recent,usecols=COLUMNS[:10])
        if start is not None:
            frame=frame[frame.time>=start]
        if end is not None:
            frame=frame[frame.time<end]
        frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=COLUMNS[:10])
    return pd.concat(frames,ignore_index=True).sort_values("time",kind="stable").drop_duplicates("time").reset_index(drop=True)


def fetch_history(start,end,workers=12,dataset="klines"):
    requests=[(s,p,d) for p,d in periods(start,end) if dataset=="klines" or p=="monthly" for s in SYMBOLS]
    with httpx.Client(timeout=18) as client, ThreadPoolExecutor(workers) as pool:
        return list(pool.map(lambda args:download(client,*args,dataset=dataset),requests))


def refresh_funding(symbol,start=None):
    from cesh.feeds.catalog import Feed, query
    from cesh.feeds.network import fetch
    import json
    key=datetime_now_ms()
    start=start if start is not None else key-32*86400000
    url=query("https://fapi.binance.com","/fapi/v1/fundingRate",symbol=symbol,
              startTime=start,endTime=key,limit=1000)
    payload,error,_=fetch(Feed("BinanceUSD",symbol,"funding",url,60),url)
    if error or not payload:
        return {"url":url,"error":error or "empty reply"}
    data=json.loads(payload)
    if not isinstance(data,list) or any(x["symbol"]!=symbol for x in data):
        raise ValueError("unexpected funding rate reply")
    ROOT.mkdir(parents=True,exist_ok=True)
    target=ROOT/f"{symbol}-recent-funding.json"
    tmp=target.with_suffix("."+uuid4().hex+".tmp")
    tmp.write_text(json.dumps({"url":url,"sha256":hashlib.sha256(payload).hexdigest(),"rows":data}),
                   encoding="utf8")
    os.replace(tmp,target)
    return {"symbol":symbol,"count":len(data),"url":url}


def datetime_now_ms():
    return time.time_ns()//1_000_000


def load_funding(symbol):
    import numpy as np
    frames=[]
    for path in sorted(ROOT.glob(f"{symbol}-fundingRate-*.zip")):
        checksum=path.with_suffix(".sha256")
        if not checksum.exists() or hashlib.sha256(path.read_bytes()).hexdigest()!=checksum.read_text().strip():
            continue
        with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as stream:
            frames.append(pd.read_csv(stream))
    recent=ROOT/f"{symbol}-recent-funding.json"
    if recent.exists():
        import json
        rows=json.loads(recent.read_text(encoding="utf8"))["rows"]
        if rows:
            frame=pd.DataFrame(rows)
            # Exchange timestamps may differ from the nominal settlement by one millisecond.
            observed=frame["fundingTime"].astype("int64").to_numpy()
            scheduled=(observed+500)//1000*1000
            intervals=np.r_[8,np.diff(scheduled)/3600000]
            frames.append(pd.DataFrame({"calc_time":scheduled,"last_funding_rate":frame["fundingRate"],
                                        "funding_interval_hours":intervals}))
    if not frames:
        return None
    data=pd.concat(frames).sort_values("calc_time",kind="stable").drop_duplicates("calc_time").dropna()
    return tuple(data[col].to_numpy(dtype=dtype) for col,dtype in
                 (("calc_time","int64"),("last_funding_rate",float),("funding_interval_hours",float)))


if __name__=="__main__":
    import json
    parser=argparse.ArgumentParser()
    parser.add_argument("--start",type=date.fromisoformat,default=date(2020,1,1))
    parser.add_argument("--end",type=date.fromisoformat,required=True)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--dataset",choices=("klines","fundingRate"),default="klines")
    args=parser.parse_args()
    manifest=fetch_history(args.start,args.end,dataset=args.dataset)
    args.manifest.write_text(json.dumps(manifest,indent=2),encoding="utf8")
    print(sum(x["status"]=="verified" for x in manifest),"/",len(manifest),"verified")
