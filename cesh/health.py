"""CESH 2A read-only local health. Run with control_center Python."""
import json, sqlite3, time, datetime, shutil, sys, contextlib, urllib.request
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
ROOT=Path(__file__).resolve().parents[1]
REG=Path(__file__).with_name("registry.json")
def utc(t):
    return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat(timespec="seconds") if t else None
def fresh(ts,budget,now):
    if budget is None:return None
    return bool(ts and -5<=now-ts<=budget)
def registry():
    rows=json.loads(REG.read_text(encoding="utf8"))["modules"]
    if len(set(r["module_id"] for r in rows))!=16:raise ValueError("registry IDs")
    for r in rows:
        r["project_path"]=str((ROOT/r["project_path"]).resolve())
        r["database_paths"]=[str((ROOT/x).resolve()) for x in r["database_paths"]]
    return rows
def get(port,path):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}{path}",timeout=4) as response:
        if response.status!=200 or response.url!=f"http://127.0.0.1:{port}{path}":raise ValueError()
        if path in ("/api/tb/health","/api/health","/api/lab"):
            return json.load(response)
        if not response.read(1):raise ValueError()
        return {}
def dbcheck(f,now):
    checks={
        "cesh.sqlite3":("select max(received_at) from feed_attempts where outcome='ok'",1e6,180),
        "wci.sqlite3":("select max(received_at) from whale_data_quality where status!='error'",1000,None),
        "tb.sqlite3":("select max(received) from bars",1000,240),
        "whales.sqlite":("select max(t) from stamps",1000,None),
        "paper.db":("select max(t) from signals",1,None),
        "history.db":("select max(t) from fills",1000,None),
        "market.db":("select max(ts) from snap",1,4500)}
    sql,unit,budget=checks[f.name]
    with contextlib.closing(sqlite3.connect(f.as_uri()+"?mode=ro",uri=True,timeout=1)) as c:
        t=c.execute(sql).fetchone()[0]
        t=t/unit if t else None
        error=None
        if f.name=="cesh.sqlite3":
            e=c.execute("select max(received_at) from feed_attempts where outcome='failed'").fetchone()[0]
            if e and now-e/unit<86400:error="feed failures "+utc(e/unit)
        if f.name=="wci.sqlite3":
            e=c.execute("select max(received_at) from whale_data_quality where status='error'").fetchone()[0]
            if e and (not t or e/unit>t):error="WCI query failed "+utc(e/unit)
        if f.name=="market.db" and t and c.execute("select count(distinct ex) from snap where ts=?",(t,)).fetchone()[0]<2:
            error="partial exchange coverage"
        if f.name=="paper.db" and c.execute("select count(*) from paper where status in ('等待','持有') and due<?",(now-100,)).fetchone()[0]:
            error="overdue settlement"
    return dict(readable=True,watermark=utc(t),fresh=fresh(t,budget,now),error=error)
def snapshot():
    import psutil
    rows=registry();now=time.time()
    sockets={c.laddr.port:c.pid for c in psutil.net_connections("tcp") if c.status=="LISTEN"}
    processes={}
    for x in psutil.process_iter(["name"]):
        if not (x.info['name'] or '').lower().startswith("python"):continue
        try:
            processes[x.pid]=(x,Path(x.cwd()),[Path(z).name for z in x.cmdline()[1:]],x.ppid())
            x.cpu_percent()
        except (OSError,psutil.Error):pass
    parents={v[3] for v in processes.values()}
    time.sleep(.12)
    metrics={}
    for pid,(x,d,cmd,pp) in processes.items():
        if any(v[3]==pid and v[1]==d and v[2]==cmd for v in processes.values()):continue
        try:metrics[pid]=dict(pid=pid,ppid=pp,cpu_pct=x.cpu_percent(),rss_mb=round(x.memory_info().rss/1048576,1))
        except psutil.Error:pass
    free=shutil.disk_usage(ROOT).free
    cache={};responses={};owners={}
    for r in rows:
        i=r["module_id"];owner=r["owner"];port=r["port"]
        if not r["enabled"]:
            r["status"]="purple" if r["category"]=="legacy" else "gray"
            continue
        root=next(Path(a["project_path"]) for a in rows if a["module_id"]==owner)
        if owner=='tb':root=ROOT
        names={"lab":["radar.py"],"core":["cesh.feeds.service"],"yaobi":["public_snapshots.py","scanner.py"],
               "tb":["top_bottom.app:app","top_bottom.serve"],"cc":["app.py","app:app"],"pro":["app.py","app:app"]}[owner]
        ids=[pid for pid in metrics if processes[pid][1]==root and any(n in processes[pid][2] for n in names)]
        r.update(processes=[metrics[pid] for pid in ids],duplicate=len(ids)>1,databases={},http=None,tasks=None)
        errors=[];fatal=False
        for path in r["database_paths"]:
            f=Path(path)
            if path not in cache:
                try:cache[path]=dbcheck(f,now)
                except Exception as e:cache[path]=dict(readable=False,error=type(e).__name__)
            result=cache[path];r["databases"][f.name]=result
            if not result["readable"]:fatal=True
            if result.get("error"):errors.append(f.name+" "+result["error"])
            if result.get("fresh") is False:errors.append("stale "+f.name)
            if not r["last_success_at"]:r["last_success_at"]=result.get("watermark")
        if port and ids:
            try:
                if sockets.get(port) not in ids:raise ValueError("owner mismatch")
                path=r["health_check"]
                if (port,path) not in responses:responses[port,path]=get(port,path)
                data=responses[port,path];r["http"]=200
                if i=="lab":
                    r["tasks"]=data["jobs"]
                    r["last_success_at"]=utc(data["last_scan"]) if data["valid"] else None
                    r["coverage"]=[data["valid"],data["total"]]
                    if not all(data["jobs"].values()):fatal=True;errors.append("worker down")
                    if data["valid"]<data["total"] or not fresh(data["last_scan"],300,now) or data["error"]:errors.append("scan incomplete")
                    if not fresh(data["quotes"],35,now) or not fresh(data["scoring"],1200,now):errors.append("worker lag")
                if i=="tb":
                    r["tasks"]=data["collector"]
                    if data["database"]!="ok" or data["collector"]!="running":errors.append("collector")
                    r["source_errors"]=len(data["errors"])
                    if data["errors"] or any(not s.get("connected") for s in data["websockets"].values()):errors.append("source degraded")
                if i=="paper":
                    state=data["status"]
                    if not fresh(state.get("quote_tick"),35,now) or "有效报价" not in state["quotes"]:errors.append("quotes")
                if i in ("B01","T01","wci","history"):errors.append("on demand; no continuous SLA")
            except Exception as e:fatal=True;r["http"]=False;errors.append(type(e).__name__)
        if i=="core" and ids:
            try:
                with (ROOT/"logs/phase2_1_events.jsonl").open("rb") as f:
                    f.seek(max(0,f.seek(0,2)-65536));lines=f.readlines()
                t=next(j["utc_us"]/1e6 for j in (json.loads(l) for l in reversed(lines) if l.strip()) if j["kind"]=="heartbeat" and j["pid"] in ids)
                r["tasks"]=utc(t)
                if not fresh(t,90,now):errors.append("heartbeat overdue")
            except Exception:errors.append("heartbeat unavailable")
        if free<2*1024**3:errors.append("low disk")
        if owner=="lab" and 8793 in sockets and sockets[8793] not in ids:
            errors.append("inspect secondary port 8793")
        if len(ids)>1:fatal=True;errors.append("duplicate")
        if port and port in sockets and not ids:fatal=True;errors.append("foreign listener")
        if i!=owner and owners.get(owner) in ("red","yellow"):errors.append("host degraded")
        if i=="lab":r["jobs_mode"]="history on demand"
        if i in ("cc","pro") and not ids:r["last_success_at"]=None
        if i=="yaobi":r["tasks"]="hourly; public snapshots only"
        r["last_error"]=" / ".join(errors) or None
        r["status"]="red" if fatal else "gray" if not ids else "yellow" if errors else "green"
        if i==owner:owners[owner]=r["status"]
    return dict(as_of=utc(now),free_bytes=free,modules=rows)
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Origin") not in (None,"http://127.0.0.1:8766","http://localhost:8766") or self.headers.get("Host") not in ("127.0.0.1:8766","localhost:8766") or self.path not in ("/health","/registry"):return self.send_error(404)
        try:data=json.dumps(snapshot() if self.path=="/health" else registry(),ensure_ascii=False).encode()
        except Exception:return self.send_error(503)
        self.send_response(200);self.send_header("Content-Type","application/json; charset=utf-8");self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    def log_message(self,*args):pass
if __name__=="__main__":
    import os
    stop=ROOT/"logs"/f"health-{os.getpid()}.local"
    with HTTPServer(("127.0.0.1",8766),Handler) as server:
        server.timeout=1
        while not stop.exists():server.handle_request()
