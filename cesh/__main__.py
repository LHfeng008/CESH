import argparse
import json
from contextlib import closing
from pathlib import Path
from . import maintenance
from .records import raw, register, snapshot
from .storage import ROOT, engine, init, path, rows

def main():
    p=argparse.ArgumentParser(description="CESH 数据基础设施")
    sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("init","health","quality","backup","serve"):
        sub.add_parser(cmd)
    r=sub.add_parser("restore")
    r.add_argument("source",type=Path)
    r.add_argument("target",type=Path)
    sub.add_parser("archive").add_argument("day")
    ingest=sub.add_parser("ingest-file",help="保存只读采集的原始文件及可选快照说明")
    ingest.add_argument("payload",type=Path)
    ingest.add_argument("manifest",type=Path)
    t=sub.add_parser("token-add")
    for k in ("chain","address","symbol"):
        t.add_argument(k)
    sub.add_parser("token-find").add_argument("symbol")
    a=p.parse_args()
    if a.cmd=="init":
        init()
        print(path())
    elif a.cmd=="health":
        with closing(maintenance.ro(path())) as db:
            print(json.dumps(dict(database=str(path()),revision=maintenance.validate(db),integrity="ok")))
    elif a.cmd=="backup":
        print(maintenance.backup())
    elif a.cmd=="restore":
        print(maintenance.copy_database(a.source,a.target))
    elif a.cmd=="archive":
        print(maintenance.archive(a.day))
    elif a.cmd=="serve":
        from .worker import serve
        serve()
    else:
        if not path().is_file():
            p.error("Run init first")
        with engine().begin() as db:
            if a.cmd=="ingest-file":
                spec=json.loads(a.manifest.read_text(encoding="utf-8"))
                if set(spec)-{"observation","snapshots"}:
                    p.error("Unknown manifest section")
                observation=spec["observation"]
                allowed={"source","endpoint","asset","source_time","event_time","received_at","status","version","job_id"}
                if set(observation)-allowed:
                    p.error("Unknown observation field")
                record=raw(db,a.payload.read_bytes(),**observation)
                for entry in spec.get("snapshots",[]):
                    snapshot(db,entry["table"],entry["identity"],record,entry["unit"],entry["values"],entry.get("version","1"))
                print(record)
            elif a.cmd=="token-add":
                db.exec_driver_sql("BEGIN IMMEDIATE")
                print(register(db,a.chain,a.address,a.symbol))
            elif a.cmd=="token-find":
                print(json.dumps([dict(x) for x in rows(db,"""SELECT t.id,t.symbol,t.name,c.chain_id,k.address
                    FROM tokens t JOIN token_contracts k ON k.token_id=t.id JOIN chains c ON c.id=k.chain_id
                    WHERE t.symbol=:s ORDER BY t.id""",s=a.symbol)],ensure_ascii=False))
            else:
                import pandas as pd
                from .quality import inspect
                db.exec_driver_sql("BEGIN IMMEDIATE")
                result=inspect(db)
                folder=ROOT/"outputs"
                folder.mkdir(exist_ok=True)
                dest=folder/("QUALITY_"+result["run_id"]+".json")
                result["details"]=pd.DataFrame([dict(r) for r in rows(db,
                    "SELECT rule,entity,entity_id,detail FROM data_quality_checks WHERE run_id=:run ORDER BY id",
                    run=result["run_id"])]).to_dict("records")
        if a.cmd=="quality":
            with dest.open("x",encoding="utf-8") as f:
                json.dump(result,f,ensure_ascii=False,indent=2)
            print(dest)

if __name__=="__main__":
    main()
