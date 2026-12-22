import json

import numpy as np
import pandas as pd
import pytest

from .absorption import MINUTE, Market, Settings, evaluate, features, signal_score, smt, track
from .absorption_study import outcomes, summarize


def fixture(bottom=True):
    n=100
    t=1800230400000
    rng=np.arange(n)
    low=101+.25*np.sin(rng)
    low[55]=100
    low[59:80]=101.5
    low[80]=99
    low[81:]=100.5
    close=low+.9
    close[80]=101.8
    high=close+.25
    high[80]=102
    high[82:]=103.1
    close[82:]=102.8
    op=close+.05
    op[80]=101.5
    volume=np.ones(n)*100
    volume[80]=300
    buy=volume/2
    buy[80]=75
    if not bottom:
        op,high,low,close=200-op,200-low,200-high,200-close
        buy=volume-buy
    return pd.DataFrame(dict(time=t+rng*MINUTE,open=op,high=high,low=low,close=close,
                             volume=volume,buy=buy,quote=volume*close,trades=np.full(n,30)))


@pytest.mark.parametrize("side",[ "bottom","top"])
def test_features_and_causal_transitions(side):
    frame=fixture(side=="bottom")
    data=Market(frame,"BTCUSDT")
    model=evaluate(data,None,80,side)
    f=model["features"]
    assert f["volume_ratio"]==3
    assert f["wick_ratio"]==pytest.approx(2.5/3)
    assert f["pressure"]==.75
    assert f["price_sweep"] and f["price_reclaim"]
    assert f["available_at"]==f["open_time"]+MINUTE
    assert f["pivot_available_at"]<=f["available_at"]
    stages={e["stage"]:e["available_at"] for e in model["events"]}
    assert stages["DETECTED"]==f["available_at"]
    assert stages["RETEST"]==f["available_at"]+MINUTE
    assert stages["LOCAL_BREAKOUT"]>=f["available_at"]+2*MINUTE
    prefix=evaluate(Market(frame.iloc[:81],"BTCUSDT"),None,80,side)
    assert prefix["events"]==[e for e in model["events"] if e["available_at"]<=f["available_at"]]
    assert model["initial_score"]["features"]["spot_cvd"]=="UNKNOWN"
    json.dumps(model,allow_nan=False)


def test_sync_and_peer_asymmetry():
    frame=fixture()
    btc=Market(frame,"BTCUSDT")
    peer=frame.copy()
    peer.loc[80,"low"]=100.2
    eth=Market(peer,"ETHUSDT")
    settings=Settings()
    point=features(btc,80,"bottom",settings)
    evidence=smt(btc,eth,80,"bottom",settings,point)
    assert evidence["confirmed"] is True
    assert evidence["swept_symbol"]=="BTCUSDT"
    assert evidence["btc_change"]<0<evidence["eth_change"]
    eth=Market(peer.drop(index=80),"ETHUSDT")
    assert smt(btc,eth,80,"bottom",settings,point)["confirmed"] is None


def test_missing_zero_and_no_division_error():
    frame=fixture()
    frame.loc[80,["open","high","low","close"]]=100
    frame.loc[80,["volume","buy"]]=0
    model=evaluate(Market(frame,"BTCUSDT"),None,80,"bottom")
    assert model["features"]["pressure"] is None
    assert model["features"]["wick_ratio"] is None
    assert model["initial_score"]["features"]["wick"]=="UNKNOWN"
    assert signal_score({})["coverage"]==0


def test_outcomes_next_open_and_funding():
    data=Market(fixture(),"BTCUSDT")
    i=80
    result=outcomes(data,i,"bottom")
    assert result["entry_time"]==data.time[i+1]
    assert result["entry"]==data.open[i+1]
    no_rates=summarize(data,[i],"bottom",5)
    rates=(np.array([data.time[80],data.time[83],data.time[90]]),
           np.array([0,.001,0]),np.array([8,8,8]))
    costed=summarize(data,[i],"bottom",5,rates)
    assert costed["mean_return"]==pytest.approx(no_rates["mean_return"]-.001)
    assert costed["funding_covered_count"]==1



def test_official_golden_fixture():
    from .absorption_api import replay
    from .absorption_archive import EVENT, ROOT
    if not all((ROOT/f"{s}-golden-rest.csv").is_file() for s in ("BTCUSDT","ETHUSDT")):
        pytest.skip("download Binance official golden window first")
    r=replay(EVENT)
    assert r["verified"]
    btc=r["symbols"]["BTCUSDT"]
    eth=r["symbols"]["ETHUSDT"]
    for block in (btc,eth):
        assert all(x["actual"]==pytest.approx(x["reference"]) for x in block["reference_checks"].values())
        assert block["reference_anchor_audit"]["reference_bar_is_confirmed_swing"]
    assert btc["actual"]["trades"]==17451
    assert eth["actual"]["trades"]==7050
    assert not btc["bottom"]["features"]["price_reclaim"]
    assert not eth["bottom"]["features"]["price_sweep"]
    assert not eth["bottom"]["qualified"]
    extreme=replay(EVENT,Settings(pivot_policy="extreme"))
    assert extreme["symbols"]["BTCUSDT"]["bottom"]["qualified"]
    assert extreme["symbols"]["BTCUSDT"]["bottom"]["features"]["pivot_price"]==42522
    assert not extreme["symbols"]["ETHUSDT"]["bottom"]["qualified"]
    audit=btc["reference_anchor_audit"]
    stages={(e["stage"],e.get("level_type")):e["available_at"] for e in audit["events"]}
    assert stages["DETECTED",None]==EVENT+MINUTE
    assert stages["RETEST",None]==EVENT+2*MINUTE
    assert stages["LOCAL_BREAKOUT","spike"]==EVENT+2*MINUTE
    assert stages["LOCAL_BREAKOUT","previous_three"]==EVENT+3*MINUTE
    assert stages["MTF_CONFIRMED",None]==EVENT+12*MINUTE
    assert stages["STRUCTURE_CONFIRMED",None]==EVENT+30*MINUTE
    assert next(b["end"] for b in eth["bars"] if b["time"]>EVENT and b["close"]>1325.42)==EVENT+21*MINUTE


def test_oi_archives_sort_deduplicate_and_hide_future_records():
    from .absorption_enrich import oi_pair
    frame=pd.DataFrame({"create_time":["2026-12-16 18:15:00","2026-12-16 18:05:00",
                                      "2026-12-16 18:10:00","2026-12-16 18:05:00"],
                        "sum_open_interest":[50,100,110,100]})
    cutoff=int(pd.Timestamp("2026-12-16 18:19:00",tz="UTC").timestamp()*1000)
    evidence=oi_pair(frame,cutoff)
    assert evidence["quantity_change"]==pytest.approx(.1)
    assert evidence["available"]==cutoff-4*MINUTE