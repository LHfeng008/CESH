"""Exercise the supported import and query entry points using isolated TEST records."""
import json
import os
import subprocess
import sys
from pathlib import Path
from cesh.storage import ROOT, engine, init, insert, rows

def test_cli_identity_import_and_atomic_failure(tmp_path,monkeypatch):
    monkeypatch.setenv("CESH_DB",str(tmp_path/"TEST_cli.sqlite3"))
    def cli(*args,check=True):
        return subprocess.run([sys.executable,"-m","cesh",*map(str,args)],cwd=ROOT,
                              capture_output=True,text=True,check=check)
    cli("init")
    address="0x"+"ec"*20
    token=cli("token-add","eip155:1",address,"TEST").stdout.strip()
    assert json.loads(cli("token-find","TEST").stdout)[0]["id"]==int(token)
    with engine().begin() as db:
        ex=insert(db,"exchanges",name="TEST",kind="CEX")
        pair=insert(db,"trading_pairs",exchange_id=ex,instrument="TEST",product="TEST",base_symbol="TEST",quote_symbol="TEST")
    payload=tmp_path/"TEST.bin"
    payload.write_bytes(b"TEST\x00payload")
    manifest=tmp_path/"TEST.json"
    spec={"observation":{"status":"TEST","source":"TEST","endpoint":"TEST","asset":"TEST"},
          "snapshots":[{"table":"market_snapshots","identity":pair,"unit":"TEST","values":{"price":"9.01"}}]}
    manifest.write_text(json.dumps(spec))
    cli("ingest-file",payload,manifest)
    spec["snapshots"][0]["identity"]=999
    manifest.write_text(json.dumps(spec))
    assert cli("ingest-file",payload,manifest,check=False).returncode
    with engine().connect() as db:
        assert rows(db,"SELECT count(*) n FROM raw_data_records")[0]["n"]==1
        assert rows(db,"SELECT price FROM market_snapshots")[0]["price"]=="9.01"
    assert json.loads(cli("health").stdout)["integrity"]=="ok"
