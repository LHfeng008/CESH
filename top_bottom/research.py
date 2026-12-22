"""Closed-bar research with time-aligned indicators and next-open execution."""
import math
from collections import deque

from .market import gaps

PRESETS = dict(zip(("1m","5m","15m","30m","1h","4h","1d","1w"),
                   ((6,15,85),(14,25,75),(14,28,72),(14,30,70),
                    (14,30,70),(14,28,72),(14,25,75),(14,30,80))))


class Average:
    def __init__(self, n, alpha=None):
        self.window = deque(maxlen=n)
        self.n, self.alpha, self.value = n, alpha, None

    def push(self, value):
        if value is None:
            return None
        if self.alpha is not None and self.value is not None:
            self.value += self.alpha*(value-self.value)
            return self.value
        self.window.append(value)
        if len(self.window) == self.n:
            self.value = sum(self.window)/self.n
            return self.value
        return None


def indicators(bars):
    previous = fast_slow = None
    output = []
    for b in bars:
        if not b["confirmed"]:
            continue
        if previous is None or previous["end"] != b["time"]:
            previous = None
            emas = {n:Average(n,2/(n+1)) for n in (9,12,20,26,50,100,200)}
            smas = {n:Average(n) for n in (20,50,200)}
            rsi = {n:(Average(n,1/n),Average(n,1/n)) for n in (6,14,24)}
            atr, signal = Average(14,1/14), Average(9,2/10)
            volumes = {n:Average(n) for n in (20,60)}
            bollinger = deque(maxlen=20)
            obv = 0
            cvd = 0 if b["buy"] is not None else None
        close = b["close"]
        delta = close-previous["close"] if previous else None
        item = {"time":b["time"],"available_at":b["end"],"close":close}
        for n,avg in emas.items():
            item[f"ema{n}"] = avg.push(close)
        for n,avg in smas.items():
            item[f"sma{n}"] = avg.push(close)
        for n,(up,down) in rsi.items():
            gain = up.push(max(delta,0) if delta is not None else None)
            loss = down.push(max(-delta,0) if delta is not None else None)
            item[f"rsi{n}"] = (None if gain is None else
                (50 if gain == loss == 0 else 100*gain/(gain+loss)))
        tr = b["high"]-b["low"]
        if previous:
            tr = max(tr,abs(b["high"]-previous["close"]),abs(b["low"]-previous["close"]))
        item["atr14"] = atr.push(tr)
        item["atr_percent"] = 100*item["atr14"]/close if item["atr14"] is not None else None
        fast_slow = item["ema12"]-item["ema26"] if item["ema26"] is not None else None
        item["macd"] = fast_slow
        item["macd_signal"] = signal.push(fast_slow)
        item["macd_hist"] = fast_slow-item["macd_signal"] if item["macd_signal"] is not None else None
        base = volumes[20].value
        item["volume_ratio"] = b["volume"]/base if base else None
        for n,avg in volumes.items():
            item[f"volume_ma{n}"] = avg.push(b["volume"])
        bollinger.append(close)
        mid = item["sma20"]
        width = 2*math.sqrt(sum((x-mid)**2 for x in bollinger)/20) if mid is not None else None
        item.update(bb_upper=mid+width if width is not None else None,
                    bb_lower=mid-width if width is not None else None)
        if delta:
            obv += math.copysign(b["volume"],delta)
        if cvd is not None:
            cvd = cvd + 2*b["buy"]-b["volume"] if b["buy"] is not None else None
        item.update(obv=obv,cvd=cvd)
        previous = b
        output.append(item)
    return output


def score(interval, series):
    n,low,high = PRESETS[interval]
    last = series[-1] if series else {}
    rsi = last.get(f"rsi{n}")
    feature = lambda value: {"rsi_component":value, "contribution":15*value,
                             "normalized_partial_score":round(100*value,2)}
    return {"available_at": last.get("available_at"),"coverage":.15 if rsi is not None else 0,
            "confidence":None,"formal":False,"rsi":rsi,"parameters_version":"rsi-v1",
            "top":feature(max(0,min(1,(rsi-50)/(high-50)))) if rsi is not None else None,
            "bottom":feature(max(0,min(1,(50-rsi)/(50-low)))) if rsi is not None else None,
            "missing_groups":["价格结构","成交量","OI","资金费率","现货与合约资金","清算","链上与ETF","宏观","多周期共振"],
            "reason":"部分评分仅供观察，覆盖率不足以正式触发"}


def swings(bars, size=3):
    for i in range(size,len(bars)-size):
        window = bars[i-size:i+size+1]
        if gaps(window) or any(not b["confirmed"] for b in window):
            continue
        current = bars[i]
        for side,column,compare in (("top","high",max),("bottom","low",min)):
            prices = [b[column] for b in window]
            value = current[column]
            if value == compare(prices) and prices.count(value) == 1:
                yield dict(side=side,price=value,time=current["time"],
                           confirmed_at=window[-1]["end"], index=i)


def backtest(bars, params):
    if len(bars)<30 or gaps(bars) or any(not x["confirmed"] for x in bars):
        raise ValueError("需要至少 30 根连续且已收线的 K 线")
    n,low,high = PRESETS[bars[0]["interval"]]
    previous = position = None
    pending = 0
    fees = 0
    cash = params["initial"]
    fee,slip = params["fee_bps"]/10000,params["slip_bps"]/10000
    peak = cash
    trades,curve = [],[]
    for i,(b,x) in enumerate(zip(bars,indicators(bars))):
        if pending == -1 and position:
            price = b["open"]*(1-slip)
            quantity, entry_time, entry, debit = position
            cost = quantity*price*fee
            cash = quantity*price-cost
            fees += cost
            trades.append(dict(entry_time=entry_time,exit_time=b["time"],entry=entry,
                               exit=price,pnl=cash-debit,quantity=quantity))
            position = None
        elif pending == 1 and position is None and i<len(bars)-1:
            price = b["open"]*(1+slip)
            quantity = cash/(price*(1+fee))
            fees += quantity*price*fee
            position = (quantity,b["time"],price,cash)
            cash = 0
        equity = position[0]*b["close"] if position else cash
        peak = max(peak,equity)
        curve.append(dict(time=b["end"],equity=equity,drawdown=1-equity/peak,
                          benchmark=params["initial"]*b["close"]/bars[0]["open"]))
        value = x[f"rsi{n}"]
        pending = 0
        if previous is not None and value is not None:
            if previous <= low < value:
                pending = 1
            elif previous < high <= value:
                pending = -1
        previous = value
    return {"strategy":"rsi-v1 spot long","start":bars[0]["time"],"end":bars[-1]["end"],
            "bars":len(bars),"trades":trades,"equity":curve,"fees":fees,
            "open_position":position is not None,
            "return":curve[-1]["equity"]/params["initial"]-1,
            "max_drawdown":max(x["drawdown"] for x in curve),
            "win_rate":sum(t["pnl"]>0 for t in trades)/len(trades) if trades else None}
