"""CESH-B01 and CESH-T01 point-in-time research on synchronized USD-M bars."""
from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd

MINUTE = 60_000
PERIODS = {"15m":15,"30m":30,"1h":60,"4h":240,"1d":1440,"1w":10080}
HORIZONS = (1,3,5,10,15,30,60,120,240,480,720,1440)
WEIGHTS = dict(mtf=15,sweep_reclaim=15,volume=10,wick=10,absorption=10,smt=15,
               rsi_divergence=5,retest=5,local_breakout=5,liquidations=5,spot_cvd=5)


@dataclass(frozen=True)
class Settings:
    volume:float=2.5
    wick:float=.60
    pressure:float=.65
    mtf_count:int=4
    rsi:float=35
    lookback:int=180
    min_separation:int=10
    min_sweep_atr:float=0
    max_wait:int=240
    require_smt:bool=False
    pivot_policy:str="recent"


def divide(a,b):
    a,b=np.asarray(a,dtype=float),np.asarray(b,dtype=float)
    return np.divide(a,b,out=np.full(np.broadcast_shapes(a.shape,b.shape),np.nan),where=b!=0)


def wilder(values,n=14):
    if len(values)<n:
        return np.full(len(values),np.nan)
    seeded=np.concatenate((np.full(n-1,np.nan),[np.mean(values[:n])],values[n:]))
    return pd.Series(seeded).ewm(alpha=1/n,adjust=False).mean().to_numpy()


def momentum(time,close,width):
    result=np.full(len(close),np.nan)
    cuts=np.r_[0,np.flatnonzero(np.diff(time)!=width)+1,len(time)]
    for a,b in zip(cuts[:-1],cuts[1:]):
        delta=np.diff(close[a:b])
        up=wilder(np.maximum(delta,0))
        down=wilder(np.maximum(-delta,0))
        result[a+1:b]=np.where((up==0)&(down==0),50,100*divide(up,up+down))
    return result


def aggregate(frame,period):
    width=period*MINUTE
    offset=4*1440*MINUTE if period==10080 else 0
    group=((frame.time.to_numpy()-offset)//width)*width+offset
    table=frame.groupby(group,sort=True).agg(close=("close","last"),count=("time","size"),
                 open=("open","first"),high=("high","max"),low=("low","min"))
    table=table[table["count"]==period].copy()
    table["end"]=table.index+width
    table["rsi"]=momentum(table.index.to_numpy(),table.close.to_numpy(),width)
    return table


def scalar(value):
    return float(value) if np.isfinite(value) else None


class Market:
    def __init__(self, frame, symbol):
        self.symbol=symbol
        self.time=frame.time.to_numpy(dtype="int64")
        self.n=len(frame)
        for name in ("open","high","low","close","volume","buy","quote"):
            setattr(self,name,frame[name].to_numpy(dtype=float))
        self.trades=frame.trades.to_numpy(dtype="int64")
        self.delta=2*self.buy-self.volume
        self.range=self.high-self.low
        self.body=abs(self.open-self.close)
        self.lower=np.minimum(self.open,self.close)-self.low
        self.upper=self.high-np.maximum(self.open,self.close)
        gaps=np.r_[True,np.diff(self.time)!=MINUTE] if self.n else np.array([],dtype=bool)
        group=np.cumsum(gaps)
        prior=frame.volume.groupby(group).transform(lambda x:x.shift().rolling(20).mean())
        self.volume_ratio=divide(self.volume,prior.to_numpy())
        self.rsi=momentum(self.time,self.close,MINUTE)
        prev=np.r_[self.close[0],self.close[:-1]]
        prev[gaps]=self.close[gaps]
        tr=np.maximum(self.range,np.maximum(abs(self.high-prev),abs(self.low-prev)))
        self.atr=np.full(self.n,np.nan)
        boundaries=np.r_[np.flatnonzero(gaps),self.n]
        for a,b in zip(boundaries[:-1],boundaries[1:]):
            self.atr[a:b]=wilder(tr[a:b])
        self.tables={p:aggregate(frame,n) for p,n in PERIODS.items()}
        self.tables["5m"]=aggregate(frame,5)
        self.heat_series={p:(t["end"].to_numpy(),t["rsi"].to_numpy()) for p,t in self.tables.items()}
        self.pivots={}
        self.pivot_times={}
        for side,prices in (("bottom",self.low),("top",-self.high)):
            center=np.arange(3,self.n-3)
            valid=(self.time[center+3]-self.time[center-3]==6*MINUTE)
            for d in (-3,-2,-1,1,2,3):
                valid &= prices[center]<prices[center+d]
            self.pivots[side]=center[valid]
            self.pivot_times[side]=self.time[center[valid]]

    def bars(self,start,end):
        a,b=np.searchsorted(self.time,[start,end])
        return [{"time":int(self.time[i]),"end":int(self.time[i]+MINUTE),
                 **{k:scalar(getattr(self,k)[i]) for k in
                    ("open","high","low","close","volume","buy","delta","rsi")},
                 "trades":int(self.trades[i])} for i in range(a,b)]

    def index(self,time):
        i=int(np.searchsorted(self.time,time))
        return i if i<self.n and self.time[i]==time else None

    def prior(self,i,side,settings,target=None):
        pivots=self.pivots[side]
        now=self.time[i]
        lo,hi=np.searchsorted(self.pivot_times[side],
                              [now-settings.lookback*MINUTE,now-settings.min_separation*MINUTE+1])
        available=pivots[lo:hi]
        available=available[available+3<=i]
        if target is not None:
            available=available[abs(self.time[available]-target)<=5*MINUTE]
            if len(available):
                return int(available[np.argmin(abs(self.time[available]-target))])
        elif len(available):
            if settings.pivot_policy=="extreme":
                prices=self.low[available] if side=="bottom" else -self.high[available]
                return int(available[np.argmin(prices)])
            return int(available[-1])
        return None

    def heat(self,available_at,side,threshold):
        values={}
        for p in PERIODS:
            times,rsi=self.heat_series[p]
            j=np.searchsorted(times,available_at,side="right")-1
            values[p]=scalar(rsi[j]) if j>=0 and available_at-times[j]<PERIODS[p]*MINUTE else None
        compar=(lambda x:x<=threshold) if side=="bottom" else (lambda x:x>=100-threshold)
        extreme=(lambda x:x<30) if side=="bottom" else (lambda x:x>70)
        return {"rsi":values,"hits":sum(compar(x) for x in values.values() if x is not None),
                "extreme":sum(extreme(x) for x in values.values() if x is not None),
                "available":sum(x is not None for x in values.values())}


def signal_score(flags):
    return {"raw":sum(v for k,v in WEIGHTS.items() if flags.get(k) is True),
            "coverage":sum(v for k,v in WEIGHTS.items() if flags.get(k) is not None)/100,
            "features":{k:"UNKNOWN" if flags.get(k) is None else ("PASS" if flags[k] else "FAIL")
                        for k in WEIGHTS}}


def features(data,i,side,parameters,pivot=None):
    bottom=side=="bottom"
    sign=1 if bottom else -1
    time=int(data.time[i])
    extremes=data.low if bottom else data.high
    pivot=data.prior(i,side,parameters) if pivot is None else pivot
    low=extremes[i]
    level=extremes[pivot] if pivot is not None else None
    pressure=divide(data.volume[i]-data.buy[i] if bottom else data.buy[i],data.volume[i]).item()
    location=divide((data.close[i]-data.low[i]) if bottom else (data.high[i]-data.close[i]),data.range[i]).item()
    wick=data.lower[i] if bottom else data.upper[i]
    ratio=divide(wick,data.range[i]).item()
    distance=sign*(level-low) if level is not None else np.nan
    sweep_atr=divide(distance,data.atr[i]).item()
    sweep=bool(distance>0 and (parameters.min_sweep_atr==0 or sweep_atr>=parameters.min_sweep_atr)) if level is not None else None
    reclaim=bool(sign*(data.close[i]-level)>0) if level is not None else None
    neckline=None
    if pivot is not None and time-data.time[pivot]==(i-pivot)*MINUTE and pivot+1<i:
        neckline=scalar(max(data.high[pivot+1:i]) if bottom else min(data.low[pivot+1:i]))
    return {"open_time":time,"available_at":time+MINUTE,"lower_wick":scalar(data.lower[i]),
            "upper_wick":scalar(data.upper[i]),"body":scalar(data.body[i]),"range":scalar(data.range[i]),
            "wick_ratio":scalar(ratio),"lower_wick_ratio":scalar(divide(data.lower[i],data.range[i]).item()),
            "upper_wick_ratio":scalar(divide(data.upper[i],data.range[i]).item()),
            "close_location":scalar(location),"volume_ratio":scalar(data.volume_ratio[i]),
            "aggressive_sell_volume":scalar(data.volume[i]-data.buy[i]),"aggressive_buy_volume":scalar(data.buy[i]),
            "aggressive_sell_ratio":scalar(divide(data.volume[i]-data.buy[i],data.volume[i]).item()),
            "pressure":scalar(pressure),"delta":scalar(data.delta[i]),"price_sweep":sweep,"price_reclaim":reclaim,
            "pivot_time":int(data.time[pivot]) if pivot is not None else None,
            "pivot_available_at":int(data.time[pivot+3]+MINUTE) if pivot is not None else None,
            "pivot_price":scalar(level) if level is not None else None,"extreme":scalar(low),
            "sweep_distance":scalar(distance),"sweep_pct":scalar(divide(distance,level).item()) if level is not None else None,
            "sweep_atr":scalar(sweep_atr),"reclaim_distance":scalar(sign*(data.close[i]-level)) if level is not None else None,
            "neckline":neckline,"rsi":scalar(data.rsi[i]),"pivot_rsi":scalar(data.rsi[pivot]) if pivot is not None else None}


def smt(data,peer,i,side,params,own):
    pivot_time=own["pivot_time"]
    j=peer.index(data.time[i]) if peer else None
    p=peer.prior(j,side,params,pivot_time) if j is not None and pivot_time is not None else None
    if p is None:
        return {"confirmed":None,"reason":"missing synchronized minute or aligned confirmed pivot"}
    first=own["extreme"]/own["pivot_price"]-1
    other=(peer.low if side=="bottom" else peer.high)
    second=other[j]/other[p]-1
    btc,eth=(first,second) if data.symbol=="BTCUSDT" else (second,first)
    btc_data,btc_index,eth_data,eth_index=(data,i,peer,j) if data.symbol=="BTCUSDT" else (peer,j,data,i)
    sign=1 if side=="bottom" else -1
    return {"confirmed":bool((sign*first<0)!=(sign*second<0)),
            "swept_symbol":data.symbol if sign*first<0 else (peer.symbol if sign*second<0 else None),
            "peer_pivot_time":int(peer.time[p]),"peer_pivot_price":float(other[p]),
            "btc_change":float(btc),"eth_change":float(eth),"relative_strength":float(btc-eth),
            "rsi_difference":scalar(btc_data.rsi[btc_index]-eth_data.rsi[eth_index]),
            "volume_ratio_difference":scalar(btc_data.volume_ratio[btc_index]-eth_data.volume_ratio[eth_index]),
            "quote_volume_difference":scalar(btc_data.quote[btc_index]-eth_data.quote[eth_index]),
            "oi_difference":None}


def evaluate(data,peer,i,side,params=Settings(),timeline=True,pivot=None,context=None):
    f=features(data,i,side,params,pivot)
    heat=data.heat(f["available_at"],side,params.rsi)
    divergence=smt(data,peer,i,side,params,f)
    above=lambda x,t: None if x is None else bool(x>=t)
    bottom=side=="bottom"
    sign=1 if bottom else -1
    wick=f["lower_wick" if bottom else "upper_wick"]
    wick_pass=above(f["wick_ratio"],params.wick)
    flags=dict(mtf=True if heat["hits"]>=params.mtf_count else
               (False if heat["hits"]+len(PERIODS)-heat["available"]<params.mtf_count else None),
               sweep_reclaim=None if f["price_sweep"] is None else f["price_sweep"] and f["price_reclaim"],
               volume=above(f["volume_ratio"],params.volume),
               wick=wick_pass and wick>=2*f["body"] if wick_pass is not None else None,
               absorption=None if f["pressure"] is None or f["close_location"] is None else
               bool(f["pressure"]>=params.pressure and f["close_location"]>=.70),
               smt=divergence["confirmed"],rsi_divergence=None if f["pivot_rsi"] is None or f["rsi"] is None
               else bool(f["price_sweep"] and sign*(f["rsi"]-f["pivot_rsi"])>0))
    if context:
        point=context.get(data.symbol,{})
        btc=context.get("BTCUSDT",{}).get("oi_change")
        eth=context.get("ETHUSDT",{}).get("oi_change")
        divergence["oi_difference"]=btc-eth if btc is not None and eth is not None else None
        if point.get("spot") is not None:
            flags["spot_cvd"]=sign*point["spot"]["delta"]>0
    initial=flags.copy()
    events=[]
    confirmed={}
    def record(stage,time,**details):
        events.append(dict(stage=stage,available_at=int(time),score=signal_score(flags),**details))
    t=f["available_at"]
    if flags["mtf"]:
        record("WATCH",t)
    detected=all(flags[k] for k in ("volume","wick","sweep_reclaim"))
    if detected:
        record("DETECTED",t)
    absorbed=detected and flags["absorption"]
    if absorbed:
        record("ABSORPTION",t)
        if flags["smt"]:
            record("SMT_CONFIRMED",t)
    qualified=absorbed and bool(flags["mtf"]) and (not params.require_smt or flags["smt"] is True)
    if timeline and detected:
        track(data,i,side,params,f,flags,record,confirmed)
    return {"model":"CESH-B01" if bottom else "CESH-T01","symbol":data.symbol,"features":f,
            "mtf":heat,"smt":divergence,"initial_flags":initial,"initial_score":signal_score(initial),
            "qualified":qualified,"events":events,"confirmations":confirmed,
            "parameters":asdict(params),"context":context.get(data.symbol) if context else None}


def track(data,i,side,params,f,flags,record,confirmed):
    bottom=side=="bottom"
    sign=1 if bottom else -1
    opposite=data.high if bottom else data.low
    extremes=data.low if bottom else data.high
    prior=sign*max(sign*opposite[i-3:i]) if i>=3 and data.time[i]-data.time[i-3]==3*MINUTE else None
    repaired={}
    for label in ("5m","15m"):
        table=data.tables[label]
        window=table[(table["end"]>f["available_at"]) &
                     (table["end"]<=f["available_at"]+params.max_wait*MINUTE)]
        rows=window[((window.close-window.open)*sign>0) & ((window.close-data.close[i])*sign>0)]
        repaired[label]=int(rows["end"].iloc[0]) if len(rows) else None
    mtf_time=max(repaired.values()) if all(repaired.values()) else None
    for j in range(i+1,min(i+params.max_wait+1,data.n)):
        if data.time[j]-data.time[j-1]!=MINUTE:
            break
        t=data.time[j]+MINUTE
        if sign*(data.close[j]-f["extreme"])<0:
            record("INVALIDATED",t,reason="close_beyond_spike")
            return
        if j==i+1:
            flags["retest"]=bool(sign*(extremes[j]-f["extreme"])>=0)
            if flags["retest"]:
                record("RETEST",t)
        for kind,level in (("spike",opposite[i]),("previous_three",prior)):
            if level is not None and kind not in confirmed and sign*(data.close[j]-level)>0:
                flags["local_breakout"]=True
                confirmed[kind]=int(t)
                record("LOCAL_BREAKOUT",t,level_type=kind)
        if mtf_time==t:
            record("MTF_CONFIRMED",t,repairs=repaired)
        if f["neckline"] is not None and "structure" not in confirmed and sign*(data.close[j]-f["neckline"])>0:
            confirmed["structure"]=int(t)
            record("STRUCTURE_CONFIRMED",t)
            return
        if j==i+params.max_wait:
            record("INVALIDATED",t,reason="timeout")


def candidate_indices(data,side,volume=1.5,wick=.4):
    favorable=data.lower if side=="bottom" else data.upper
    return np.flatnonzero((divide(favorable,data.range)>=wick) & (data.volume_ratio>=volume))
