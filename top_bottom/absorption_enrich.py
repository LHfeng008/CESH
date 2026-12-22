"""Targeted official OI and spot evidence for the SMT ablation cohort."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from zipfile import ZipFile

import httpx
import numpy as np
import pandas as pd

from .absorption import Market, MINUTE, evaluate
from .absorption_archive import ROOT, SYMBOLS, download, load, load_funding
from .absorption_context import _rest, OI_WIDTH
from .absorption_study import EMBARGO, HOLDOUT, VALIDATE, summarize
from .reversals import detect


def oi_pair(frame,available):
    ordered=frame.assign(time=pd.to_datetime(frame.create_time,utc=True,errors="coerce"))
    ordered=ordered.dropna(subset=["time","sum_open_interest"]).sort_values("time")
    # Drop timestamps whose duplicated records disagree on the actual base quantity.
    ranges=ordered.groupby("time").sum_open_interest.nunique()
    ordered=ordered[~ordered.time.isin(ranges[ranges>1].index)].drop_duplicates("time")
    millis=ordered.time.dt.as_unit("ms").astype("int64").to_numpy()
    pos=np.searchsorted(millis,available-OI_WIDTH,side="right")-1
    if pos<1 or millis[pos]-millis[pos-1]!=OI_WIDTH or available-millis[pos]>2*OI_WIDTH:
        return None
    previous=float(ordered.sum_open_interest.iloc[pos-1])
    last=float(ordered.sum_open_interest.iloc[pos])
    if not np.isfinite(previous) or not np.isfinite(last) or previous<=0:
        return None
    return {"observed":int(millis[pos]),"available":int(millis[pos]+OI_WIDTH),
            "quantity_change":last/previous-1}


def oi_from_archive(client,symbol,available):
    observed_day=datetime.fromtimestamp((available-OI_WIDTH)/1000,timezone.utc).date()
    feed=[]
    archives=[]
    days=[observed_day]
    if (available-OI_WIDTH)%86400000<OI_WIDTH:
        from datetime import timedelta
        days.insert(0,observed_day-timedelta(days=1))
    for day in days:
        receipt=download(client,symbol,"daily",day.isoformat(),dataset="metrics")
        archives.append(receipt)
        if receipt["status"]!="verified":
            continue
        path=ROOT/receipt["file"]
        with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as stream:
            feed.append(pd.read_csv(stream,usecols=["create_time","sum_open_interest"]))
    receipt=archives[-1]
    if len(archives)>1:
        receipt=receipt|{"preceding_day":archives[0]}
    return receipt,oi_pair(pd.concat(feed,ignore_index=True),available) if feed else None


def context(client,symbol,available):
    receipt,oi=oi_from_archive(client,symbol,available)
    spot=_rest(symbol,"spot",available-MINUTE,available-1)
    tick=next((r for r in spot.get("rows",[]) if r["available"]==available),None)
    return {"oi":oi,"oi_source":receipt,"spot":tick,
            "spot_source":{k:v for k,v in spot.items() if k!="rows"}}


def structure_flags(data,i,side):
    current=data.time[i]+MINUTE
    bars=data.bars(int(current-220*MINUTE),int(current))
    for b in bars:
        b["confirmed"]=True
        b["interval"]="1m"
    confirmed=detect(bars)
    return sorted({r["strategy"] for r in confirmed if r["side"]==side and
                   r["stage"]=="CONFIRMED_PATTERN" and current-60*MINUTE<=r["time"]<=current})


def enrich(path, target):
    report=json.loads(path.read_text(encoding="utf8"))
    markets={s:Market(load(s),s) for s in SYMBOLS}
    funding={s:load_funding(s) for s in SYMBOLS}
    selected={}
    normalized=set()
    for block in report["results"]:
        symbol,side=block["symbol"],block["side"]
        data=markets[symbol]
        peer=markets[SYMBOLS[0] if symbol==SYMBOLS[1] else SYMBOLS[1]]
        cohort=[]
        for available in block["event_times"]:
            i=data.index(available-MINUTE)
            model=evaluate(data,peer,i,side,timeline=False)
            if model["smt"]["confirmed"] is True:
                cohort.append((i,available))
                normalized.add((symbol,available))
        selected[symbol,side]=cohort
    with httpx.Client(timeout=12) as client, ThreadPoolExecutor(12) as pool:
        features=dict(zip(sorted(normalized),pool.map(lambda pair:context(client,*pair),sorted(normalized))))
    for block in report["results"]:
        symbol,side=block["symbol"],block["side"]
        data=markets[symbol]
        cohort=selected[symbol,side]
        evidence=[]
        for i,available in cohort:
            cx=features[symbol,available]
            e={"index":i,"available":available,**cx}
            e["oi_pass"]=None if not cx["oi"] else cx["oi"]["quantity_change"]<0
            e["cvd_pass"]=None if not cx["spot"] else (cx["spot"]["delta"]>0 if side=="bottom" else cx["spot"]["delta"]<0)
            e["structure"]=structure_flags(data,i,side)
            evidence.append(e)
        def split(rows):
            index=np.array([e["index"] for e in rows],dtype=int)
            t=data.time[index]
            return {k:summarize(data,index[v],side,30,funding[symbol]) for k,v in
                    {"train":t<VALIDATE-EMBARGO,"validation":(t>=VALIDATE)&(t<HOLDOUT-EMBARGO),
                     "holdout":t>=HOLDOUT}.items()}
        g=[e for e in evidence if e["oi_pass"] is True]
        h=[e for e in g if e["cvd_pass"] is True]
        both=[e for e in h if e["structure"]==["123","2B"]]
        block["ablation"].update(G=split(g),H=split(h),I=split(both))
        block["ancillary_filters"]={
            "paired_cohort":len(evidence),"oi_available":sum(e["oi_pass"] is not None for e in evidence),
            "cvd_available":sum(e["cvd_pass"] is not None for e in evidence),
            "oi_available_baseline":split([e for e in evidence if e["oi_pass"] is not None]),
            "cvd_available_baseline":split([e for e in evidence if e["cvd_pass"] is not None]),
            "both_available_baseline":split([e for e in evidence if e["oi_pass"] is not None and e["cvd_pass"] is not None]),
            "oi_only":split(g),"cvd_only":split([e for e in evidence if e["cvd_pass"] is True]),
            "both":split(h),"structure_confirmed_123_and_2b":split(both),
            "rules":"After F, G requires declining base-asset OI from two 5m points with one-interval availability lag. H additionally requires same-minute Binance spot delta aligned to reversal. I requires both 123 and 2B confirmed in the preceding 60 minutes.",
            "events":evidence}
        block.pop("unrun_filters",None)
        print(symbol,side,len(evidence),len(g),len(h),len(both),flush=True)
    tmp=target.with_suffix(".enrich-tmp")
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
    tmp.replace(target)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("target",type=Path)
    args=parser.parse_args()
    enrich(args.source,args.target)
