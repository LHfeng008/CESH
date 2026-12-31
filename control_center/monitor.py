"""Read-only collector inspection. All writes stay in the control center."""
import contextlib
import json
import re
import sqlite3
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
import psutil
from protocol import ROOT, STATE, read_events, utc

PROJECT = ROOT.parent
DB = PROJECT / "data" / "cesh.sqlite3"
EXPECTED_PID = -1
EXPECTED_START = 0
SOURCES = ["BinanceSpot","BinanceUSD","OKX","DEXScreener","GeckoTerminal","RPC-ethereum","RPC-base","RPC-bsc","RPC-solana"]
NAMES = dict(zip(SOURCES,["Binance Spot","Binance USD-M","OKX","DEX Screener","GeckoTerminal","Ethereum RPC","Base RPC","BNB Chain RPC","Solana RPC"]))

def redact(value):
    return re.sub(r'(?i)(api[_-]?key|authorization|password|secret|token)\s*[=:]\s*[^\s,;]+',r'\1=[已隐藏]',str(value))

def tail(path, limit=262144):
    if not path.is_file():
        return ""
    with path.open("rb") as handle:
        size = handle.seek(0,2)
        handle.seek(max(0,size-limit))
        data = handle.read(limit)
    if size>limit:
        data = data.partition(b"\n")[2]
    return data.decode("utf8",errors="replace")

def heartbeat():
    global EXPECTED_PID, EXPECTED_START
    try:
        pid=int((PROJECT/"logs/feeds.ready").read_text().strip())
        p=psutil.Process(pid)
        if Path(p.cwd())!=PROJECT or 'cesh.feeds.service' not in p.cmdline():raise ValueError()
        EXPECTED_PID,EXPECTED_START=pid,p.create_time()
    except (OSError,ValueError,psutil.Error):
        EXPECTED_PID,EXPECTED_START=-1,0
    path = PROJECT / "logs" / "phase2_1_events.jsonl"
    events=[]
    malformed=0
    for line in tail(path).splitlines():
        try:
            row=json.loads(line)
            if row.get("pid")==EXPECTED_PID:
                events.append(row)
        except ValueError:
            malformed+=1
    beats=[e for e in events if e.get("kind")=="heartbeat"]
    return beats[-1] if beats else None, events, malformed

def process_state(beat):
    result=dict(pid=EXPECTED_PID,state="UNKNOWN",start=None,expected_start=EXPECTED_START,
                heartbeat=beat.get("utc_us",0)/1e6 if beat else None,elapsed_seconds=None,remaining_seconds=None,
                milestone=EXPECTED_START+72*3600,detail="未取得进程证据")
    try:
        if EXPECTED_PID<0:return dict(result,state="STOPPED")
        proc=psutil.Process(EXPECTED_PID)
        started=proc.create_time()
        result["start"]=started
        if abs(started-EXPECTED_START)>2:
            result.update(state="MISMATCH",detail="PID 已复用，启动时间不匹配")
            return result
        elapsed=time.time()-started
        age=time.time()-result["heartbeat"] if beat else None
        result.update(state="RUNNING" if age is not None and age<90 else "STALE",
            detail="进程与启动时间一致" if age is not None and age<90 else "进程存活，心跳过期或未取得",
            elapsed_seconds=max(0,elapsed),remaining_seconds=max(0,72*3600-elapsed),
            memory_bytes=proc.memory_info().rss)
    except psutil.NoSuchProcess:
        result.update(state="STOPPED",detail="PID 不存在，准确退出时刻未取得")
        if beat:
            result["elapsed_seconds"]=max(0,result["heartbeat"]-EXPECTED_START)
    except (psutil.AccessDenied,OSError) as exc:
        result["detail"]=redact(exc)
    return result

@contextlib.contextmanager
def database(seconds=2):
    conn=sqlite3.connect(DB.resolve().as_uri()+"?mode=ro",uri=True,timeout=.1)
    conn.row_factory=sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    deadline=time.monotonic()+seconds
    conn.set_progress_handler(lambda:int(time.monotonic()>deadline),5000)
    try:
        yield conn
    finally:
        conn.close()

def db_metrics():
    at=int(time.time()*1e6)
    since=at-600000000
    data=dict(state="UNKNOWN",sampled_at=at/1e6,window_seconds=600,sources=[],tasks=[],error=None)
    try:
        with database() as conn:
            data["journal_mode"]=conn.execute("PRAGMA journal_mode").fetchone()[0]
            data["schema"]=conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            data["raw_count"]=conn.execute("SELECT count(*) FROM raw_data_records").fetchone()[0]
            data["normalized_count"]=conn.execute("SELECT count(*) FROM feed_observations").fetchone()[0]
            data["last_write"]=conn.execute("SELECT max(recorded_at) FROM raw_data_records").fetchone()[0]
            jobs=conn.execute("SELECT id,name,source,cadence_seconds FROM collection_jobs").fetchall()
            totals={source:dict(key=source,name=NAMES[source],attempts=0,ok=0,failed=0,code429=0,code520=0,
                network_errors=0,duplicates=0,returned_items=0,last_success=None,last_failure=None,last_error=None,
                latency_sum=0,latency_samples=0,stale_tasks=0,task_count=0) for source in SOURCES}
            for j in jobs:
                if j["source"] not in totals:
                    continue
                s=totals[j["source"]]
                summary=conn.execute("""SELECT count(*) attempts,coalesce(sum(outcome='ok'),0) ok,
                    coalesce(sum(outcome!='ok'),0) failed,coalesce(sum(detail='HTTP 429'),0) c429,
                    coalesce(sum(detail='HTTP 520'),0) c520,coalesce(sum(duplicates),0) duplicates,
                    coalesce(sum(items),0) items,
                    coalesce(sum(CASE WHEN request NOT LIKE 'wss:%' THEN received_at-started_at END),0) latency,
                    coalesce(sum(request NOT LIKE 'wss:%'),0) latency_samples
                    FROM feed_attempts WHERE job_id=? AND received_at>=? AND received_at<?""",(j["id"],since,at)).fetchone()
                latest=conn.execute("SELECT received_at,outcome,detail FROM feed_attempts WHERE job_id=? ORDER BY received_at DESC LIMIT 1",(j["id"],)).fetchone()
                success=conn.execute("SELECT received_at FROM feed_attempts WHERE job_id=? AND outcome='ok' ORDER BY received_at DESC LIMIT 1",(j["id"],)).fetchone()
                failure=conn.execute("SELECT received_at,detail FROM feed_attempts WHERE job_id=? AND outcome!='ok' ORDER BY received_at DESC LIMIT 1",(j["id"],)).fetchone()
                stale=latest is None or at-latest["received_at"]>j["cadence_seconds"]*2e6
                task=dict(id=j["id"],name=j["name"],source=j["source"],cadence=j["cadence_seconds"],
                    state="未采集" if latest is None else "超期" if stale else "异常" if latest["outcome"]!="ok" else "正常",
                    last=latest["received_at"]/1e6 if latest else None,attempts=summary["attempts"],failed=summary["failed"])
                data["tasks"].append(task)
                for target,src in [("attempts","attempts"),("ok","ok"),("failed","failed"),("code429","c429"),
                    ("code520","c520"),("duplicates","duplicates"),("returned_items","items"),
                    ("latency_sum","latency"),("latency_samples","latency_samples")]:
                    s[target]+=summary[src]
                s["task_count"]+=1
                s["stale_tasks"]+=int(stale)
                if success:
                    s["last_success"]=max(s["last_success"] or 0,success[0]/1e6)
                if failure and failure[0]/1e6>(s["last_failure"] or 0):
                    s["last_failure"]=failure[0]/1e6
                    s["last_error"]=redact(failure[1])
            for s in totals.values():
                s["success_rate"]=s["ok"]/s["attempts"] if s["attempts"] else None
                s["latency_ms"]=s.pop("latency_sum")/s["latency_samples"]/1000 if s["latency_samples"] else None
                s["state"]="未采集" if not s["task_count"] else "超期" if s["stale_tasks"] else "异常" if s["failed"] else "正常"
            data["sources"]=list(totals.values())
            data["task_count"]=len(jobs)
            data["recent_attempts"]=sum(s["attempts"] for s in totals.values())
            data["state"]="OK"
    except (OSError,sqlite3.Error) as exc:
        data.update(state="ERROR",error=redact(exc))
    data["files"]={s or "database":Path(str(DB)+s).stat().st_size if Path(str(DB)+s).exists() else None for s in ("","-wal","-shm")}
    return data

def integrity():
    try:
        with database(2) as conn:
            result=[r[0] for r in conn.execute("PRAGMA quick_check")]
            return dict(at=utc(),state="OK" if result==["ok"] else "ERROR",result=result,method="quick_check")
    except (sqlite3.Error,OSError) as exc:
        return dict(at=utc(),state="UNKNOWN",result=[redact(exc)],method="quick_check，2秒上限")

def task_state():
    try:
        events=read_events()
        return dict(status=events[-1]["snapshot"] if events else None,events=events[-100:],error=None)
    except (ValueError,OSError,KeyError) as exc:
        return dict(status=None,events=[],error=redact(exc))

def roadmap():
    rows=[]
    for name in ("0","0.1","1","2","2.1","3","4","5","6"):
        approved=name in {"0","0.1","1","2"}
        evidence={"0":"Phase 0 报告及用户批准 Phase 1","0.1":"Phase 0.1 报告及用户批准 Phase 1",
                  "1":"Phase 1 测试报告及用户批准 Phase 2","2":"Phase 2 初步部署报告及用户批准 Phase 2.1"}.get(name)
        rows.append(dict(phase="Phase "+name,status="已批准" if approved else "验证中" if name=="2.1" else "待定义",
            approval="用户已批准" if approved else "待验收" if name=="2.1" else "未授权",
            tasks=None,completed=None,tests={"1":"22 项当前回归覆盖（详见测试文件）","2":"22 项验收测试记录"}.get(name,"见原报告" if approved else "未取得"),
            blocker="连续72小时证据待核验" if name=="2.1" else None,
            evidence=evidence or "当前用户任务" if name=="2.1" else evidence))
    return rows

def log_entries():
    result=[]
    task=task_state()
    for e in task["events"]:
        result.append(dict(at=e["at"],task=e["task_id"],module="task",level=e["level"],message=e["message"]))
    _,events,_=heartbeat()
    for e in events[-100:]:
        result.append(dict(at=datetime.fromtimestamp(e["utc_us"]/1e6,timezone.utc).isoformat(),task=str(e["pid"]),
            module="runtime",level="ERROR" if e["kind"] in {"write_failure","stop"} else "INFO",message=e["kind"]+" "+json.dumps(e.get("details",{}),ensure_ascii=False)))
    try:
        with database() as conn:
            for row in conn.execute("""SELECT a.received_at,j.name,a.outcome,a.detail FROM feed_attempts a
                JOIN collection_jobs j ON j.id=a.job_id ORDER BY a.id DESC LIMIT 200"""):
                result.append(dict(at=datetime.fromtimestamp(row[0]/1e6,timezone.utc).isoformat(),task=row[1],
                    module="collector",level="INFO" if row[2]=="ok" else "ERROR",message=redact(row[3] or row[2])))
    except (sqlite3.Error,OSError):
        pass
    for file in sorted((PROJECT/"logs").glob("feeds-*.err"),key=lambda p:p.stat().st_mtime,reverse=True)[:3]:
        for line in tail(file,16384).splitlines()[-30:]:
            result.append(dict(at=None,task=file.name,module="error",level="ERROR",message=redact(line)))
    for file in sorted((ROOT/"logs").glob("incidents.jsonl")):
        for line in tail(file).splitlines()[-50:]:
            try:
                e=json.loads(line)
                result.append(dict(at=e["at"],task="34484",module="monitor",level="ERROR",message=e["message"]))
            except ValueError:
                pass
    for test in (task["status"] or {}).get("test_results",[]):
        result.append(dict(at=(task["status"] or {}).get("updated_at"),task=(task["status"] or {}).get("task_id"),module="test",level="INFO",message=str(test)))
    return sorted(result,key=lambda r:r["at"] or "",reverse=True)

def artifact_files():
    files=list(PROJECT.glob("*.md"))
    for folder in (PROJECT/"outputs", ROOT/"outputs"):
        if folder.exists():
            files += [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in {".md",".json",".xml"}]
    files+=list(ROOT.glob("*.md"))
    unique={str(p.resolve()):p for p in files if not p.is_symlink()}
    return sorted(unique.values(),key=lambda p:p.name)

class Monitor:
    def __init__(self):
        self.history=deque(maxlen=120)
        self.incident_state=None
        self.last_integrity=0
        self.check={"state":"UNKNOWN","result":["等待首次检查"]}
        self.data={}
        psutil.cpu_percent(None)

    def sample(self):
        beat,events,malformed=heartbeat()
        proc=process_state(beat)
        if proc["state"] in {"STOPPED","MISMATCH","STALE"} and self.incident_state!=proc["state"]:
            folder=ROOT/"logs"
            folder.mkdir(exist_ok=True)
            with (folder/"incidents.jsonl").open("a",encoding="utf8") as h:
                h.write(json.dumps(dict(at=utc(),pid=EXPECTED_PID,state=proc["state"],last_heartbeat=proc["heartbeat"],
                    message=proc["detail"],evidence=proc),ensure_ascii=False)+"\n")
        self.incident_state=proc["state"]
        db=db_metrics()
        if time.monotonic()-self.last_integrity>300:
            self.check=integrity()
            self.last_integrity=time.monotonic()
        memory=psutil.virtual_memory()
        disk=psutil.disk_usage(str(PROJECT.anchor))
        net=psutil.net_io_counters()
        cpu=psutil.cpu_percent(None)
        task=task_state()
        self.history.append(dict(at=time.time(),cpu=cpu,memory=memory.percent,
            database=db["files"]["database"],attempts=db.get("recent_attempts")))
        self.data=dict(at=utc(),process=proc,heartbeat_parse_errors=malformed,database=db,integrity=self.check,
            resources=dict(cpu_percent=cpu,memory_percent=memory.percent,memory_used=memory.used,
                memory_total=memory.total,disk_total=disk.total,disk_free=disk.free,
                network_bytes_sent=net.bytes_sent,network_bytes_received=net.bytes_recv,network_status="系统累计字节，连通性未探测"),
            task=task,roadmap=roadmap(),history=list(self.history),project_phase="Phase 2.1 · 连续运行验证",
            milestone="连续72小时检查 · 待核验",logs=log_entries()[:300])
        return self.data
