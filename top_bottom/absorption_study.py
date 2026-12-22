"""Walk-forward summaries and next-open costed event studies."""
import argparse
from pathlib import Path
import json

import numpy as np
import pandas as pd

from .absorption import (HORIZONS, MINUTE, Market, Settings, divide, evaluate,
                         features, smt, scalar)
from .absorption_archive import EVENT, SYMBOLS, ROOT, load, load_funding

SIDES = ("bottom","top")
VALIDATE = 1672531200000  # 2023-01-01 UTC
HOLDOUT = 1735689600000   # 2025-01-01 UTC
EMBARGO = 1440*MINUTE
ROUND_TRIP_FEE = .0005
SLIPPAGE = .0002
GRID = dict(volume=(1.5,2,2.5,3,4,5),wick=(.4,.5,.6,.7,.8),pressure=(.55,.60,.65,.70,.75),
            mtf_count=(2,3,4,5,6),rsi=(25,30,35,40),lookback=(30,60,120,180,240,480),
            require_smt=(False,True))


def summarize(data, indices, side, horizon, funding=None):
    sign=1 if side=="bottom" else -1
    indices=np.asarray(indices,dtype=int)
    indices=indices[indices+horizon<data.n]
    indices=indices[(data.time[indices+horizon]-data.time[indices])==horizon*MINUTE]
    if not len(indices):
        return {"count":0}
    entry=data.open[indices+1]*(1+sign*SLIPPAGE)
    exit_price=data.close[indices+horizon]*(1-sign*SLIPPAGE)
    gross=sign*(exit_price/entry-1)
    fee=ROUND_TRIP_FEE*(1+exit_price/entry)
    # Funding is assessed only when the published settlement lies inside the holding window.
    costs=np.zeros(len(indices))
    covered=np.zeros(len(indices),dtype=bool)
    if funding is not None and len(funding[0]):
        settlements,rates,intervals=funding
        entry_time=data.time[indices+1]
        exit_time=data.time[indices+horizon]+MINUTE
        a=np.searchsorted(settlements,entry_time,side="right")
        b=np.searchsorted(settlements,exit_time,side="left")
        prefix=np.r_[0.,rates.cumsum()]
        costs=sign*(prefix[b]-prefix[a])
        previous=np.maximum(a-1,0)
        next_position=np.minimum(b,len(settlements)-1)
        gaps=np.r_[False,np.diff(settlements)>np.maximum(intervals[1:],intervals[:-1])*3600000+MINUTE]
        gap_count=np.r_[0,np.cumsum(gaps)]
        covered=(entry_time>=settlements[0])&(exit_time<=settlements[-1])&(
            gap_count[next_position+1]-gap_count[previous+1]==0)
    net=gross-fee-costs
    favorable=data.high if sign==1 else data.low
    adverse=data.low if sign==1 else data.high
    f=np.full(len(indices),-np.inf)
    a=np.full(len(indices),np.inf)
    broken=np.zeros(len(indices),dtype=bool)
    ext=data.low if sign==1 else data.high
    for k in range(1,horizon+1):
        f=np.maximum(f,sign*(favorable[indices+k]/entry-1))
        a=np.minimum(a,sign*(adverse[indices+k]/entry-1))
        broken |= sign*(ext[indices+k]-ext[indices])<0
    equity=1.
    peak=1.
    drawdown=0.
    next_i=0
    portfolio_trades=0
    for i,r in zip(indices,net):
        if i<next_i:
            continue
        equity*=max(0,1+r)
        peak=max(peak,equity)
        drawdown=max(drawdown,1-equity/peak)
        next_i=i+horizon
        portfolio_trades+=1
    wins=(f>=.005)&(~broken)
    return dict(count=len(indices),mean_return=float(net.mean()),median_return=float(np.median(net)),
                mean_mfe=float(f.mean()),mean_mae=float(a.mean()),max_mfe=float(f.max()),worst_mae=float(a.min()),
                positive_rate=float((net>0).mean()),valid_reversal_rate=float(wins.mean()),
                false_rate=float((~wins).mean()),spike_breach_rate=float(broken.mean()),
                max_drawdown=drawdown,nonoverlapping_trades=portfolio_trades,
                funding_handling="published rate applied to entry notional where available",
                funding_covered_count=int(covered.sum()), funding_total=float(costs.sum()),
                note="valid reversal reaches +0.5% with no intrabar violation of spike extreme")


def outcomes(data,i,side,funding=None):
    sign=1 if side=="bottom" else -1
    if i+1>=data.n or data.time[i+1]-data.time[i]!=MINUTE:
        return {}
    stop=min(data.n,i+1441)
    time=data.time[i+1:stop]
    mismatch=np.flatnonzero(time-data.time[i]!=np.arange(1,len(time)+1)*MINUTE)
    if len(mismatch):
        stop=i+1+int(mismatch[0])
    entry=data.open[i+1]
    favorable=data.high if sign==1 else data.low
    adverse=data.low if sign==1 else data.high
    best=sign*(favorable[i+1:stop]/entry-1)
    worst=sign*(adverse[i+1:stop]/entry-1)
    def first(mask):
        found=np.flatnonzero(mask)
        return int(found[0]+1) if len(found) else None
    target={str(t):first(best>=t) for t in (.005,.01,.02,.03)}
    barrier={}
    for upper,lower in ((.01,.005),(.02,.01),(.03,.01)):
        left,right=target[str(upper)],first(worst<=-lower)
        status=("same_bar_unknown" if left==right and left is not None else
                ("profit_first" if left is not None and (right is None or left<right) else
                 ("loss_first" if right is not None else "neither")))
        barrier[f"{upper}/{lower}"]={"outcome":status,"profit_at":left,"loss_at":right}
    windows={}
    entry_slipped=entry*(1+sign*SLIPPAGE)
    for h in HORIZONS:
        if h>len(best):
            continue
        fill=data.close[i+h]*(1-sign*SLIPPAGE)/entry_slipped
        exit_time=data.time[i+h]+MINUTE
        cost=None
        if funding is not None and len(funding[0]):
            settlements,rates,_=funding
            a=np.searchsorted(settlements,data.time[i+1],side="right")
            b=np.searchsorted(settlements,exit_time,side="left")
            if data.time[i+1]>=settlements[0] and exit_time<=settlements[-1]:
                cost=float(sign*rates[a:b].sum())
        fee=ROUND_TRIP_FEE*(1+fill)
        windows[str(h)]={"return":float(sign*(data.close[i+h]/entry-1)),
                         "mfe":float(max(best[:h])),"mae":float(min(worst[:h])),
                         "fee":float(fee),"funding":cost,
                         "net_return":float(sign*(fill-1)-fee-(cost or 0))}
    return {"entry":float(entry),"entry_time":int(data.time[i+1]),"observed_minutes":len(best),
            "time_to_target":target,"barriers":barrier,"windows":windows}


def aggregate_paths(events,horizon):
    eligible=[e for e in events if e["outcomes"].get("observed_minutes",0)>=horizon]
    def timing(values):
        hits=[v for v in values if v is not None and 0<=v<=horizon]
        return {"hits":len(hits),"median_minutes":float(np.median(hits)) if hits else None,
                "mean_minutes":float(np.mean(hits)) if hits else None}
    paths={}
    for key in (".005",".01",".02",".03"):
        target=str(float(key))
        paths[target]=timing([e["outcomes"].get("time_to_target",{}).get(target) for e in eligible])
    barrier={}
    for key in ("0.01/0.005","0.02/0.01","0.03/0.01"):
        counts=dict(profit_first=0,loss_first=0,same_bar_unknown=0,neither=0)
        for event in eligible:
            record=event["outcomes"]["barriers"][key]
            left=record["profit_at"]
            right=record["loss_at"]
            left=left if left is not None and left<=horizon else None
            right=right if right is not None and right<=horizon else None
            if left is None and right is None:
                counts["neither"]+=1
            elif left==right:
                counts["same_bar_unknown"]+=1
            elif right is None or (left is not None and left<right):
                counts["profit_first"]+=1
            else:
                counts["loss_first"]+=1
        barrier[key]=counts
    def elapsed(event,key):
        return (event[key]-event["signal_available"])//MINUTE if event[key] is not None else None
    return {"n":len(eligible),"targets":paths,"barriers":barrier,
            "first_breakout":timing([elapsed(e,"first_breakout") for e in eligible]),
            "first_retest":timing([elapsed(e,"first_retest") for e in eligible])}


def records(data,peer,side,pivot_policy):
    wick=data.lower if side=="bottom" else data.upper
    ratio=divide(wick,data.range)
    pressure=divide(data.volume-data.buy if side=="bottom" else data.buy,data.volume)
    location=divide(data.close-data.low if side=="bottom" else data.high-data.close,data.range)
    eligible=abs(data.time-EVENT)>EMBARGO
    wick_ok=(wick>=2*data.body)&(ratio>=.60)&eligible
    a=np.flatnonzero(wick_ok)
    b=np.flatnonzero(wick_ok&(data.volume_ratio>=2.5))
    broad=np.flatnonzero(eligible&(wick>=2*data.body)&(ratio>=.4)&(pressure>=.55)&
                         (data.volume_ratio>=1.5)&(location>=.70))
    low_level=[]
    options=GRID["lookback"]
    fparams={w:Settings(lookback=w,pivot_policy=pivot_policy) for w in options}
    for i in broad:
        established={}
        for w,params in fparams.items():
            p=data.prior(i,side,params)
            if p is None:
                continue
            prices=data.low if side=="bottom" else data.high
            direction=1 if side=="bottom" else -1
            if direction*(prices[i]-prices[p])<0<direction*(data.close[i]-prices[p]):
                point={"pivot_time":int(data.time[p]),"pivot_price":prices[p],"extreme":prices[i]}
                established[w]=smt(data,peer,i,side,params,point)["confirmed"]
        h=data.heat(int(data.time[i]+MINUTE),side,35) if established else {"rsi":{}}
        low_level.append((int(i),established,h["rsi"]))
    return a,b,low_level,ratio,pressure


def scan(data,peer,side,experiment=True,funding=None,pivot_policy="recent"):
    a,b,low,ratio,pressure=records(data,peer,side,pivot_policy)
    def filter_grid(variable=None,value=None,stage="E"):
        cfg=Settings() if variable is None else Settings(**{variable:value})
        found=[]
        for i,windows,rsi in low:
            if data.volume_ratio[i]<cfg.volume or ratio[i]<cfg.wick or pressure[i]<cfg.pressure:
                continue
            if stage!="C" and cfg.lookback not in windows:
                continue
            if stage in ("E","F"):
                threshold=cfg.rsi
                hits=sum((v<=threshold if side=="bottom" else v>=100-threshold)
                         for v in rsi.values() if v is not None)
                if hits<cfg.mtf_count:
                    continue
                if (stage=="F" or cfg.require_smt) and windows[cfg.lookback] is not True:
                    continue
            found.append(i)
        return np.asarray(found,dtype=int)
    def splits(indices):
        t=data.time[indices]
        blocks={"train":t<VALIDATE-EMBARGO,"validation":(t>=VALIDATE)&(t<HOLDOUT-EMBARGO),
                "holdout":t>=HOLDOUT}
        return {label:summarize(data,indices[mask],side,30,funding) for label,mask in blocks.items()}
    default=filter_grid()
    ablation={k:splits(indices) for k,indices in {
        "A":a,"B":b,"C":filter_grid(stage="C"),"D":filter_grid(stage="D"),
        "E":default,"F":filter_grid(stage="F")}.items()}
    ablation.update(G={"status":"OI history unavailable"},H={"status":"synchronized spot CVD unavailable"},
                    I={"status":"requires G/H and point-in-time 123/2B join"})
    experiments=[]
    if experiment:
        for name,values in GRID.items():
            for value in values:
                splits_result=splits(filter_grid(name,value))
                experiments.append({"parameter":name,"value":value,"train":splits_result["train"],
                                    "validation":splits_result["validation"]})
    examples=[]
    event_statistics=[]
    hold=default[data.time[default]>=HOLDOUT]
    for i in default:
        record=evaluate(data,peer,int(i),side,Settings(pivot_policy=pivot_policy))
        event_outcomes=outcomes(data,int(i),side,funding)
        first_retest=next((e["available_at"] for e in record["events"] if e["stage"]=="RETEST"),None)
        first_breakout=min((v for k,v in record["confirmations"].items() if k!="structure"),default=None)
        event_statistics.append({"signal_available":int(data.time[i]+MINUTE),"first_retest":first_retest,
                                 "first_breakout":first_breakout,"outcomes":event_outcomes,
                                 "signal_timeline":record["events"], "features":record["features"]})
        if data.time[i]>=HOLDOUT and len(examples)<25:
            record["outcome"]=event_outcomes
            examples.append(record)
    return {"symbol":data.symbol,"side":side,"count":int(len(default)),"holdout_count":int(len(hold)),
            "horizon_all":{str(h):summarize(data,default,side,h,funding) for h in HORIZONS},
            "horizon_holdout":{str(h):summarize(data,hold,side,h,funding) for h in HORIZONS},
            "ablation":ablation,"experiments":experiments,
            "path_statistics_all":{str(h):aggregate_paths(event_statistics,h) for h in HORIZONS},
            "path_statistics_holdout":{str(h):aggregate_paths([e for e in event_statistics if e["signal_available"]-MINUTE>=HOLDOUT],h) for h in HORIZONS},
            "unrun_filters":{"OI":"no verified aligned historical OI","CVD":"no synchronized Binance spot history"},
            "examples":examples,"events":event_statistics,"event_times":[int(data.time[i]+MINUTE) for i in default]}


def research(output,pivot_policy="recent",experiment=True):
    markets={}
    for symbol in SYMBOLS:
        frame=load(symbol)
        if not frame.empty:
            markets[symbol]=Market(frame,symbol)
    coverage={s:{"first":int(m.time[0]),"last":int(m.time[-1]),"bars":m.n,
                 "missing_minutes":int((m.time[-1]-m.time[0])//MINUTE+1-m.n)}
              for s,m in markets.items()}
    results=[]
    for symbol,data in markets.items():
        peer=markets.get(next(s for s in SYMBOLS if s!=symbol))
        funding=load_funding(symbol)
        for side in SIDES:
            result=scan(data,peer,side,experiment=experiment,funding=funding,pivot_policy=pivot_policy)
            results.append(result)
            print(symbol,side,result["count"],result["holdout_count"],flush=True)
    report={"pivot_policy":pivot_policy,"coverage":coverage,"results":results,"golden_excluded_plus_minus_minutes":1440,
            "fee_per_side":ROUND_TRIP_FEE,"slippage_per_side":SLIPPAGE,
            "funding":"official Binance monthly rates; coverage reported per result; entry-notional approximation"}
    tmp=output.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
    tmp.replace(output)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    parser.add_argument("--pivot-policy",choices=("recent","extreme"),default="recent")
    parser.add_argument("--baseline-only",action="store_true")
    args=parser.parse_args()
    research(args.output,args.pivot_policy,not args.baseline_only)
