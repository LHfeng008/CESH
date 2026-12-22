from datetime import datetime, timezone

import pytest

from . import market as m
from .research import backtest, indicators, score, swings

START = int(datetime(2024,1,1,tzinfo=timezone.utc).timestamp()*1000)


def row(i, price=100):
    t = START+i*60000
    return [t,price,price+1,price-1,price,100,t+59999,10000,20,60]


def series(prices):
    key = m.Key("binance","spot","BTCUSDT","1m")
    return [dict(zip(m.COLUMNS,m.normalize(key,row(i,p),START+10**8)))
            for i,p in enumerate(prices)]


def test_upsert_and_finality(tmp_path,monkeypatch):
    monkeypatch.setattr(m,"DB",tmp_path/"test.sqlite3")
    m.initialize()
    key = m.Key("binance","spot","BTCUSDT","1m")
    final = m.normalize(key,row(0),START+60001)
    intra = m.normalize(key,row(0,101),START+61000,"ws",False)
    m.save([final,intra,final])
    records = m.read(key)
    assert len(records)==1 and records[0]["close"]==100 and records[0]["confirmed"]
    assert m.read(key._replace(symbol="ETHUSDT"))==[]


def test_okx_confirm_and_timestamp():
    key = m.Key("okx","spot","BTCUSDT","1w")
    r = [START,100,101,99,100,10,1000,1000,"0"]
    assert m.normalize(key,r,START+604800001)[14]==0
    r[-1]="1"
    assert m.normalize(key,r,START+604800001)[14]==1
    r[0]+=60000
    with pytest.raises(ValueError):
        m.normalize(key,r,START+604800001)


def test_indicator_seed_and_warmup():
    out = indicators(series(range(100,160)))
    assert out[7]["ema9"] is None
    assert out[8]["ema9"]==104
    assert out[14]["rsi14"]==100
    assert out[13]["atr14"]==2
    assert out[33]["macd_signal"]==pytest.approx(7)
    assert out[0]["cvd"]==20
    assert out[0]["rsi14"] is None


def test_future_cannot_change_indicators():
    bars = series([110+i%17 for i in range(70)])
    assert indicators(bars[:50])==indicators(bars)[:50]
    bars[-1]["confirmed"]=0
    assert len(indicators(bars))==69
    assert score("1m",indicators(bars))["formal"] is False


def test_gap_resets_and_replay_rejects():
    bars = series(range(100,160))
    bars.pop(30)
    assert len(m.gaps(bars))==1
    assert indicators(bars)[30]["ema9"] is None
    with pytest.raises(ValueError):
        backtest(bars,{})


def test_swing_confirmation():
    bars = series([101,103,106,110,106,104,103,102])
    marks = list(swings(bars))
    top = next(x for x in marks if x["side"]=="top")
    assert top["time"]==bars[3]["time"] and top["confirmed_at"]==bars[6]["end"]
    assert list(swings(bars[:6]))==[]


def test_costs_and_next_bar_reproducibility():
    bars = series(list(range(150,110,-1))+list(range(111,150)))
    cfg = dict(initial=10000,fee_bps=10,slip_bps=5)
    result = backtest(bars,cfg)
    assert result==backtest(bars,cfg)
    trade = result["trades"][0]
    ix = next(i for i,b in enumerate(bars) if b["time"]==trade["entry_time"])
    values = indicators(bars)
    assert values[ix-2]["rsi6"]<=15<values[ix-1]["rsi6"]
    assert trade["entry"]==pytest.approx(bars[ix]["open"]*1.0005)
    assert result["fees"]==pytest.approx(trade["quantity"]*(trade["entry"]+trade["exit"])*.001)
    assert result["max_drawdown"]>=0



def test_reversal_and_divergence_ignore_future_prefix():
    from .patterns import divergence, scan
    from .reversals import detect
    prices = [150+(i%37)*(1+(i//37)%3)/3 for i in range(200)]
    bars = series(prices)
    end = bars[129]["end"]
    assert detect(bars[:130]) == [e for e in detect(bars) if e["time"]<=end]
    assert list(divergence(bars[:130])) == [e for e in divergence(bars) if e["available_at"]<=end]
    assert scan(bars[:130]) == [e for e in scan(bars) if e["available_at"]<=end]


def test_price_alert_uses_subsequent_closed_bar(tmp_path,monkeypatch):
    from .services import Alert, add_alert, alerts, observe_alerts
    monkeypatch.setattr(m,"DB",tmp_path/"test.sqlite3")
    clock = START+5000
    monkeypatch.setattr(m,"now",lambda:clock)
    m.initialize()
    k = m.Key("binance","spot","BTCUSDT","1m")
    rule = add_alert(Alert(exchange=k.exchange,market=k.market,symbol=k.symbol,
                           direction="above",price=105))
    m.save([m.normalize(k,row(0,107),clock,"ws",False)])
    observe_alerts()
    assert alerts()[0]["triggered"] is None
    clock = START+60001
    m.save([m.normalize(k,row(0,106),clock)])
    observe_alerts()
    record = alerts()[0]
    assert record["id"]==rule["id"]
    assert record["triggered"]==START+60000 and record["observed"]==106