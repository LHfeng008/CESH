"""All injected data and failures are TEST-only."""
import asyncio
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import pytest
from cesh.feeds.catalog import catalog
from cesh.feeds import service,report
from cesh.feeds.parsing import decode
from cesh.feeds.repository import Repository
from cesh.maintenance import ro,copy_database
from cesh.storage import init,path,now

def feed(source,kind):
    return next(f for f in catalog() if f.source==source and f.kind==kind)

@pytest.fixture
def isolated(tmp_path,monkeypatch):
    monkeypatch.setenv("CESH_DB",str(tmp_path/"TEST_feeds.sqlite3"))
    monkeypatch.setattr(report,"ROOT",tmp_path)
    init()
    with closing(sqlite3.connect(path())) as db:
        db.execute("pragma journal_mode=WAL")
    return Repository(testing=True)

def test_cex_distinct_products():
    assert len({f.key for f in catalog()})==len(catalog())
    assert decode(feed("BinanceSpot","price"),b'{"symbol":"BTCUSDT","price":"2"}')[0]["source_time"] is None
    with pytest.raises(ValueError): decode(feed("OKX","ticker"),b'{"code":"500","data":[]}')
    assert {f.market for f in catalog() if f.source=="OKX"}=={"BTC-USDT","BTC-USDT-SWAP","BTC-USD-261225"}

def test_dex_ohlcv_and_identity():
    bar=decode(feed("GeckoTerminal","bars"),b'{"data":{"attributes":{"ohlcv_list":[[100,1,2,1,2,0]]}}}')[0]
    assert bar["event_time"]==100000000 and bar["mode"]=="HISTORICAL"
    with pytest.raises(ValueError):
        decode(feed("DEXScreener","pool"),b'{"pairs":[{"chainId":"TEST","pairAddress":"wrong"}]}')

def test_rpc_network_mismatch():
    with pytest.raises(ValueError): decode(feed("RPC-ethereum","network"),b'{"result":"0x38"}')

def test_replay_and_ordered_writer(isolated):
    f=feed("BinanceSpot","price")
    t=now()
    async def run():
        s=service.Service()
        s.repo=isolated
        task=asyncio.create_task(s.writer())
        values=await asyncio.gather(*(s.save(f,t,t,b'{"price":"1"}',f.url) for _ in range(12)))
        await s.queue.put(None)
        await task
        assert values==["ok"]*12
    asyncio.run(run())
    with closing(ro(path())) as db:
        assert db.execute("select count(*),sum(duplicates) from feed_attempts").fetchone()==(12,11)
        assert db.execute("select data_status from feed_observations").fetchall()==[("TEST",)]

def test_rollback(isolated):
    f=feed("BinanceSpot","price")
    with closing(sqlite3.connect(path())) as db:
        db.execute("create trigger TEST_abort before insert on feed_attempts begin select raise(abort,'TEST');end")
    with pytest.raises(Exception,match="TEST"):
        isolated.write(f,now(),now(),b'{"price":"1"}',f.url)
    with closing(ro(path())) as db:
        assert db.execute("select count(*) from raw_data_records").fetchone()==(0,)

def test_recovery_and_empty_report(isolated):
    f=feed("BinanceSpot","price")
    assert report.reports()["feeds"][f.key]["status"]=="未采集"
    t=now()
    isolated.write(f,t,t,None,f.url,"TEST disconnected")
    isolated.write(f,t,t,b'{"price":"12"}',f.url)
    result=report.reports()["feeds"][f.key]
    assert result["interruptions"][-1][-1]=="已恢复响应"
    assert result["sample_rows"]==1 and result["failed"]==1

def test_backfill_detect_and_close(isolated):
    f=feed("BinanceSpot","bars")
    t=(now()//60000000-3)*60000
    def add(ts):
        b=json.dumps([[ts,1,1,1,1,0,ts+59999,0,0]]).encode()
        isolated.write(f,now(),now(),b,f.url)
    add(t)
    add(t+120000)
    s=service.Service()
    assert s.oldest_missing(f)==(t+60000)*1000
    add(t+60000)
    assert s.oldest_missing(f) is None

def test_concurrent_read_and_backup(isolated,tmp_path):
    f=feed("BinanceSpot","price")
    def write():
        for i in range(64):
            isolated.write(f,now(),now(),json.dumps({"price":str(i+1)}).encode(),f.url)
    with ThreadPoolExecutor() as pool,closing(ro(path())) as reader:
        active=pool.submit(write)
        while not reader.execute("select count(*) from feed_attempts").fetchone()[0]:
            if active.done(): active.result()
            time.sleep(.001)
        restored=copy_database(path(),tmp_path/"TEST_backup.db")
        active.result()
        assert reader.execute("select count(*) from feed_attempts").fetchone()[0]==64
    with closing(ro(restored)) as db:
        n=db.execute("select count(*) from feed_attempts").fetchone()[0]
        assert 1<=n<=64 and db.execute("select count(*) from raw_data_records").fetchone()[0]==n

def test_ws_reconnect_after_disconnect(isolated,monkeypatch):
    f=service.sockets()[0]
    attempts=[]
    async def run():
        s=service.Service()
        s.repo=isolated
        class Connection:
            async def __aenter__(self):
                attempts.append(1)
                if len(attempts)==1: raise ConnectionError("TEST interrupted")
                return self
            async def __aexit__(self,*args): pass
            async def recv(self):
                s.stop.set()
                return '{"s":"BTCUSDT","c":"1","E":1234}'
        async def fast_sleep(seconds):
            await asyncio.sleep(0)
        s.sleep=fast_sleep
        monkeypatch.setattr(service,"connect_host",lambda host:host)
        monkeypatch.setattr(service,"connect",lambda *a,**kw:Connection())
        writer=asyncio.create_task(s.writer())
        await asyncio.wait_for(s.ws(f),2)
        await s.queue.put(None)
        await writer
    asyncio.run(run())
    with closing(ro(path())) as db:
        assert db.execute("select outcome from feed_attempts order by id").fetchall()==[("failed",),("ok",)]
