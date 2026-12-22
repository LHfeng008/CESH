"""Run live acceptance against a running localhost instance."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import sys
import time

import httpx

root = "http://127.0.0.1:8057/api/tb"
session = httpx.Client(timeout=90)
day = 86400000
end = int(datetime.now(timezone.utc).timestamp()*1000)//day*day
start = end-90*day


def get(path, params=None):
    r = session.get(root+path,params=params)
    r.raise_for_status()
    return r.json()


def run(path, params, payload):
    r = session.post(root+path,params=params,json=payload)
    r.raise_for_status()
    job = r.json()
    while job["status"]=="running":
        time.sleep(1)
        job = get("/jobs/"+job["id"])
    return job


def study(pair):
    symbol,interval = pair
    params = dict(exchange="binance",market="spot",symbol=symbol,interval=interval)
    span = dict(start=start,end=end)
    download = run("/history/download",params,span)
    result = run("/backtest/run",params,span) if download["status"]=="done" else None
    return dict(pair=pair,download=download,backtest=result)


def main():
    groups = [(s,i) for s in ("BTCUSDT","ETHUSDT") for i in ("15m","1h")]
    with ThreadPoolExecutor(4) as executor:
        tests = list(executor.map(study,groups))
    check = []
    for exchange,market in (("okx","spot"),("okx","perp"),("binance","spot"),("binance","perp")):
        for symbol in ("BTCUSDT","ETHUSDT"):
            for interval in ("1m","5m","15m","30m","1h","4h","1d","1w"):
                params = dict(exchange=exchange,market=market,symbol=symbol,interval=interval)
                check.append(dict(params=params,quality=get("/data-quality",params),score=get("/scores",params)))
    data = dict(checked_at=datetime.now(timezone.utc).isoformat(),start=start,end=end,
                tests=tests,market_checks=check,health=get("/health"))
    with open(sys.argv[1],"w",encoding="utf8") as out:
        json.dump(data,out,ensure_ascii=False,indent=2)
    for test in tests:
        backtest = test["backtest"]
        print(test["pair"],test["download"]["status"],backtest["status"] if backtest else None,
              ({k:v for k,v in backtest["result"].items() if k not in ("trades","equity")}
               if backtest and backtest["status"]=="done" else backtest))


if __name__ == "__main__":
    main()
