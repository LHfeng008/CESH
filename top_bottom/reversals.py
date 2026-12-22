"""Bar-by-bar reversal candidates using only confirmed swing information."""
from collections import defaultdict

from .research import indicators, swings


def detect(bars, size=3):
    known = defaultdict(list)
    for pivot in swings(bars,size):
        known[pivot["confirmed_at"]].append(pivot)
    history = {"top":[],"bottom":[]}
    active = {}
    events = []
    for i,(bar,ind) in enumerate(zip(bars,indicators(bars))):
        if i and bars[i-1]["end"]!=bar["time"]:
            history = {"top":[],"bottom":[]}
            active.clear()
        for pivot in known[bar["end"]]:
            history[pivot["side"]].append(pivot)
        atr = ind["atr14"]
        if not atr:
            continue
        for side,sign in (("top",1),("bottom",-1)):
            other = "bottom" if side=="top" else "top"
            peaks = history[side]
            opposite = history[other]
            peak = peaks[-1] if peaks else None
            reaction = opposite[-1] if opposite else None
            ext = bar["high"] if sign==1 else bar["low"]
            for strategy in ("2B","123"):
                token = (strategy,side)
                state = active.get(token)

                def emit(stage,state):
                    events.append({**state,"strategy":strategy,"side":side,"stage":stage,
                                   "time":bar["end"],"price":bar["close"]})

                if state:
                    age = i-state["stage_index"]
                    beyond = sign*(bar["close"]-state["extreme"])>0
                    terminal = None
                    if beyond:
                        terminal = "INVALIDATED"
                    elif state["stage"]==1 and age>state["window"] or age>30:
                        terminal = "EXPIRED"
                    elif state["stage"]==1:
                        if strategy=="2B":
                            if sign*(bar["close"]-state["pivot"])<0:
                                state.update(stage=2,stage_index=i)
                                emit("CANDIDATE",state)
                            elif sign*(ext-state["pivot"])>1.5*state["atr"]:
                                terminal = "INVALIDATED"
                        elif age>=1 and sign*(ext-state["line"])>=-.25*atr:
                            state.update(stage=2,stage_index=i)
                            emit("CANDIDATE",state)
                    elif state["stage"]==2 and sign*(bar["close"]-state["neckline"])<-.15*atr:
                        state.update(stage=3,stage_index=i)
                        emit("CONFIRMED_PATTERN",state)
                    elif state["stage"]==3 and age>=1 and abs(ext-state["neckline"])<=.25*atr and sign*(bar["close"]-state["neckline"])<0:
                        terminal = "RETEST"
                    if terminal:
                        emit(terminal,state)
                        del active[token]
                    continue
                if not peak or not reaction or reaction["index"]<=peak["index"]:
                    continue
                distance = sign*(ext-peak["price"])
                correction = sign*(peak["price"]-reaction["price"])
                if strategy=="2B":
                    if not 20<=i-peak["index"]<=100 or correction<.5*atr or not .1*atr<=distance<=1.5*atr:
                        continue
                    stage = 2 if sign*(bar["close"]-peak["price"])<0 else 1
                    state = dict(stage=stage,stage_index=i,window=5,pivot=peak["price"],
                                 pivot_time=peak["time"],extreme=ext,neckline=reaction["price"],atr=atr)
                else:
                    if len(opposite)<2 or not 1<=i-reaction["index"]<=30:
                        continue
                    first = opposite[-2]
                    slope = (reaction["price"]-first["price"])/(reaction["index"]-first["index"])
                    line = reaction["price"]+slope*(i-reaction["index"])
                    prior = bars[i-1]["close"]
                    if sign*slope<=0 or sign*(bar["close"]-line)>=-.15*atr or sign*(prior-(line-slope))<-.15*atr:
                        continue
                    stage = 1
                    state = dict(stage=1,stage_index=i,window=10,pivot=peak["price"],
                                 pivot_time=peak["time"],extreme=peak["price"],neckline=reaction["price"],
                                 line=line,atr=atr)
                active[token]=state
                emit("CANDIDATE" if stage==2 else "STEP_1",state)
    return events
