"""Closed-bar candles and swing-based divergence evidence."""
from .market import gaps
from .research import indicators, swings


def scan(bars):
    output = []
    for i,b in enumerate(bars):
        if not b["confirmed"]:
            continue
        o,h,l,c = (b[k] for k in ("open","high","low","close"))
        body, span = abs(c-o),h-l
        up,down = h-max(o,c),min(o,c)-l
        if not span:
            continue
        back = bars[max(0,i-20):i]
        context = "uncertain"
        if len(back)==20 and not gaps([*back,b]):
            if c>back[0]["close"]*1.01:
                context="rising"
            elif c<back[0]["close"]*.99:
                context="falling"
            else:
                context="range"
        flags=[]
        if body<=.1*span:
            flags.append("doji")
            if min(up,down)>=.35*span:
                flags.append("long_legged_doji")
            if up>=.7*span:
                flags.append("gravestone_doji")
            if down>=.7*span:
                flags.append("dragonfly_doji")
        if len(back)>=5 and not gaps([*back[-5:],b]):
            if up>=max(2*body,.5*span) and h>=max(x["high"] for x in back[-5:]):
                flags.append("long_upper")
                if context in ("rising","falling"):
                    flags.append("shooting_star" if context=="rising" else "inverted_hammer")
            if down>=max(2*body,.5*span) and l<=min(x["low"] for x in back[-5:]):
                flags.append("long_lower")
                if context in ("rising","falling"):
                    flags.append("hanging_man" if context=="rising" else "hammer")
        if back and back[-1]["end"]==b["time"]:
            p=back[-1]
            if h<p["high"] and l>p["low"]:
                flags.append("inside")
            if h>p["high"] and l<p["low"]:
                flags.append("outside")
            if c>o and p["close"]<p["open"] and c>=p["open"] and o<=p["close"]:
                flags.append("bullish_engulfing")
            if c<o and p["close"]>p["open"] and c<=p["open"] and o>=p["close"]:
                flags.append("bearish_engulfing")
        if len(back)==20 and not gaps([*back,b]):
            if h>max(p["high"] for p in back) and c<max(p["high"] for p in back):
                flags.append("failed_breakout")
            if l<min(p["low"] for p in back) and c>min(p["low"] for p in back):
                flags.append("failed_breakdown")
        if flags:
            output.append(dict(time=b["time"],available_at=b["end"],trend_context=context,patterns=flags))
    return output


def divergence(bars, size=3):
    series = {i["time"]:i for i in indicators(bars)}
    previous = {}
    for p in swings(bars,size):
        old = previous.get(p["side"])
        previous[p["side"]]=p
        if old is None or gaps(bars[old["index"]:p["index"]+1]):
            continue
        direction = 1 if p["side"]=="top" else -1
        change = direction*(p["price"]-old["price"])
        for name in ("rsi14","macd","macd_hist","obv","cvd"):
            a,b = series[old["time"]][name],series[p["time"]][name]
            if a is None or b is None:
                continue
            diff = direction*(b-a)
            if change*diff<0:
                yield dict(side=p["side"],kind="regular" if change>0 else "hidden",indicator=name,
                           from_time=old["time"],time=p["time"],available_at=p["confirmed_at"],
                           from_value=a,value=b,from_price=old["price"],price=p["price"])
