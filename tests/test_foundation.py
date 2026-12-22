"""All artificial observations, assets, venues and jobs are TEST-only."""
import base64
import gzip
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError
from cesh import maintenance as m
from cesh.records import mapping, normalize, raw, register, resolve, snapshot
from cesh.quality import inspect
from cesh.storage import CONFIG, ROOT, engine, init, insert, now, path, rows

ADDR="0x"+"aB"*20
CHAINS=("eip155:1","eip155:8453","eip155:56","solana:mainnet")
MINT="1"*32

@pytest.fixture
def database(tmp_path,monkeypatch):
    monkeypatch.setenv("CESH_DB",str(tmp_path/"TEST.sqlite3"))
    monkeypatch.setitem(CONFIG["storage"],"backups",str(tmp_path/"TEST_backups"))
    init()
    return engine()

def pair(db):
    venue=insert(db,"exchanges",name="TEST venue",kind="CEX")
    return insert(db,"trading_pairs",exchange_id=venue,instrument="TEST-USD",product="TEST_SPOT",
                  base_symbol="TEST",quote_symbol="TEST_USD")

def observation(db,**kwargs):
    return raw(db,b"TEST response",status="TEST",**kwargs)

def test_init_idempotent(database):
    init()
    with closing(m.ro(path())) as db:
        assert m.validate(db)=="0003_feeds"
        assert db.execute("select count(*) from chains").fetchone()==(4,)
        assert db.execute("select count(*) from raw_data_records").fetchone()==(0,)

def test_upgrade_with_existing_history(monkeypatch,tmp_path):
    monkeypatch.setenv("CESH_DB",str(tmp_path/"TEST-upgrade.sqlite3"))
    cfg=Config(str(ROOT/"alembic.ini"))
    command.upgrade(cfg,"0001_foundation")
    with engine().begin() as db:
        observation(db)
    init()
    with closing(m.ro(path())) as db:
        assert db.execute("select payload from raw_data_records").fetchone()==(b"TEST response",)
        assert "snapshot_table" in {r[1] for r in db.execute("pragma table_info(collection_jobs)")}

def test_contract_uniqueness(database):
    with database.begin() as db:
        a=register(db,CHAINS[0],ADDR,"TEST")
        assert register(db,CHAINS[0],ADDR.lower(),"TEST")==a
        assert register(db,CHAINS[0],"0x"+"cd"*20,"TEST")!=a
        with pytest.raises(IntegrityError):
            insert(db,"token_contracts",chain_id=1,address=ADDR.lower(),token_id=a)

def test_four_chains(database):
    with database.begin() as db:
        ids=[register(db,c,MINT if c==CHAINS[-1] else ADDR,"TEST") for c in CHAINS]
        assert len(set(ids))==4
        assert rows(db,"SELECT count(*) n FROM tokens WHERE symbol='TEST'")[0]["n"]==4
    with pytest.raises(ValueError):
        normalize("solana","0"*32)
    with pytest.raises(ValueError):
        normalize("evm","0x1234")

def test_cex_mapping_history(database,monkeypatch):
    with database.begin() as db:
        p=pair(db)
        t=register(db,CHAINS[0],ADDR,"TEST")
        e=now()
        ticks=iter((e,e+2,e+3,e+4))
        monkeypatch.setattr("cesh.records.now",lambda:next(ticks))
        mapping(db,p,"base",t,"pending","TEST evidence",e)
        assert resolve(db,p,"base",e,now()) is None
        cut=e+1
        mapping(db,p,"base",t,"verified","TEST source",e,e+2)
        assert resolve(db,p,"base",e,cut) is None
        assert resolve(db,p,"base",e,e+2)==t
        mapping(db,p,"base",t,"rejected","TEST correction",e)
        assert resolve(db,p,"base",e,e+3) is None
        with pytest.raises(IntegrityError):
            mapping(db,p,"base",t,"verified","",e,now())

def test_history_and_null(database):
    with database.begin() as db:
        p=pair(db)
        for v in ("1.002","1.009"):
            i=observation(db,event_time=7)
            snapshot(db,"market_snapshots",p,i,"TEST_USD",{"price":v})
        got=rows(db,"SELECT price,volume,source_time,content_hash FROM market_snapshots s JOIN raw_data_records r ON r.id=s.raw_id ORDER BY s.id")
        assert [r["price"] for r in got]==["1.002","1.009"]
        assert all(r["volume"] is None and r["source_time"] is None and r["content_hash"]==hashlib.sha256(b"TEST response").hexdigest() for r in got)
        for sql in ("UPDATE market_snapshots SET price='0'","DELETE FROM raw_data_records"):
            with pytest.raises(IntegrityError):
                db.exec_driver_sql(sql)

def test_duplicate_timestamp_missing_delay(database):
    with database.begin() as db:
        observation(db,event_time=20,received_at=10)
        observation(db,event_time=20,received_at=10)
        raw(db,None,status="TEST",event_time=1,source_time=1,received_at=400000001)
        c=inspect(db)["counts"]
        assert c["duplicate"]==1 and c["timestamp"]==2
        assert c["delay"]==1 and c["source"]==3 and c["missing"]==3

def test_snapshot_gap_failure_and_recovery(database):
    with database.begin() as db:
        ts=now()-2000000
        job=insert(db,"collection_jobs",name="TEST job",source="TEST",endpoint="TEST",asset="TEST",
                   cadence_seconds=1,starts_at=ts,ends_at=ts+2000000,snapshot_table="market_snapshots")
        i=observation(db,job_id=job,received_at=ts,event_time=ts,source="TEST",endpoint="TEST",asset="TEST")
        snapshot(db,"market_snapshots",pair(db),i,"TEST",{"price":"-1"})
        for st in ("failed","success"):
            insert(db,"collection_logs",job_id=job,recorded_at=now(),status=st,detail="TEST")
        c=inspect(db)["counts"]
        assert c["gap"]==2 and c["recovery"]==1 and c["job_failure"]==1
        assert c["numeric"]==1 and c["identity"]==1

def test_all_snapshot_families_and_foreign_keys(database):
    with database.begin() as db:
        p=pair(db)
        t=register(db,CHAINS[0],ADDR,"TEST")
        t2=register(db,CHAINS[0],"0x"+"ee"*20,"TEST")
        contracts=[r["id"] for r in rows(db,"SELECT id FROM token_contracts ORDER BY id")]
        ex=insert(db,"exchanges",name="TEST DEX",kind="DEX")
        pool=insert(db,"dex_pools",chain_id=1,address=ADDR.lower(),exchange_id=ex,contract0=contracts[0],contract1=contracts[1])
        i=observation(db)
        for table,key,values in [("liquidity_snapshots",p,{"bid_depth":"42"}),("token_supply_snapshots",t,{"total_supply":"12345678901234567890.321"}),("dex_pool_snapshots",pool,{"reserve0":"3"})]:
            snapshot(db,table,key,i,"TEST unit",values)
            assert rows(db,f"SELECT raw_id FROM {table}")[0]["raw_id"]==i
        with pytest.raises(IntegrityError):
            snapshot(db,"market_snapshots",999,i,"TEST",{})

def test_backup_restore_all_rows(database,tmp_path):
    with database.begin() as db:
        observation(db)
        inspect(db)
    saved=m.backup()
    restored=m.copy_database(saved,tmp_path/"TEST_recovered.sqlite3")
    with closing(m.ro(path())) as source,closing(m.ro(restored)) as dest:
        assert m.validate(dest)=="0003_feeds"
        assert list(source.iterdump())==list(dest.iterdump())
    with pytest.raises(FileExistsError):
        m.copy_database(saved,restored)

def test_archive_roundtrip(database):
    with database.begin() as db:
        observation(db)
    archive=m.archive(datetime.now(timezone.utc).date().isoformat())
    with gzip.open(archive,"rt",encoding="utf-8") as f:
        item=json.loads(f.readline())
        assert item["status"]=="TEST" and base64.b64decode(item["payload_base64"])==b"TEST response"

def test_bad_backup_never_published(database,tmp_path):
    src=tmp_path/"TEST_bad.sqlite3"
    with closing(sqlite3.connect(src)) as db:
        db.execute("create table test(value)")
    dest=tmp_path/"TEST_dest.sqlite3"
    with pytest.raises(sqlite3.DatabaseError):
        m.copy_database(src,dest)
    assert not dest.exists()
