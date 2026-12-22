import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime,timezone,timedelta
from cesh.storage import ROOT,path,now
from cesh.maintenance import ro
from .catalog import catalog,sockets

def iso(us):
    return datetime.fromtimestamp(us/1000000,timezone.utc).isoformat() if us is not None else None

def reports(day=None):
    day=day or datetime.now(timezone.utc).date()
    start=int(datetime.combine(day,datetime.min.time(),timezone.utc).timestamp())*1000000
    end=min(now(),start+86400000000)
    feeds={}
    with closing(ro(path())) as db:
        db.row_factory=sqlite3.Row
        db.execute("BEGIN")
        for f in catalog()+sockets():
            attempts=db.execute("""SELECT a.* FROM feed_attempts a JOIN collection_jobs j ON j.id=a.job_id
                WHERE j.name=? AND a.received_at>=? AND a.received_at<? ORDER BY a.received_at""",(f.key,start,end)).fetchall()
            observations=db.execute("""SELECT o.*,r.content_hash FROM feed_observations o JOIN collection_jobs j ON j.id=o.job_id
                JOIN raw_data_records r ON r.id=o.raw_id WHERE j.name=? AND o.received_at>=? AND o.received_at<? ORDER BY o.id""",
                (f.key,start,end)).fetchall()
            ok=[a for a in attempts if a["outcome"]=="ok"]
            items=sum(a["items"] for a in ok)
            ts=[o for o in observations if o["event_time"] is not None]
            gaps=[]
            previous=None
            outage=None
            for a in attempts:
                if previous and a["received_at"]-previous>2*f.cadence*1000000:
                    gaps.append([iso(previous),iso(a["received_at"]),"采集间隔过长"])
                if a["outcome"]!="ok" and outage is None: outage=a["started_at"]
                if a["outcome"]=="ok" and outage is not None:
                    gaps.append([iso(outage),iso(a["received_at"]),"已恢复响应"])
                    outage=None
                previous=a["received_at"]
            if outage is not None: gaps.append([iso(outage),None,"尚未恢复"])
            if previous and end-previous>2*f.cadence*1000000: gaps.append([iso(previous),iso(end),"末端无采集"])
            n=len(observations)
            mapped=sum(o["asset_id"] is not None for o in observations)
            bar_times=sorted({o["event_time"] for o in ts}) if f.kind=="bars" else []
            holes=[[iso(a+60000000),iso(b)] for a,b in zip(bar_times,bar_times[1:]) if b-a>60000000]
            no_trades=[]
            missing_fields={}
            for o in observations:
                v=json.loads(o["values_json"])
                for k,val in v.items():
                    if val is None: missing_fields[k]=missing_fields.get(k,0)+1
                if f.kind=="bars" and ((v.get("trade_count")==0 and (v.get("close_time_ms",0)*1000)<o["received_at"])
                    or (v.get("confirmed")=="1" and float(v.get("volume",1))==0)):
                    no_trades.append(iso(o["event_time"]))
            feeds[f.key]=dict(source=f.source,attempts=len(attempts),ok=len(ok),failed=len(attempts)-len(ok),
                status=("未采集" if not attempts else "不支持" if all(a["outcome"]=="unsupported" for a in attempts)
                    else "发生异常" if len(ok)!=len(attempts) or gaps or holes else "已验证正常"),
                sample_rows=n,received_range=[iso(attempts[0]["received_at"]),iso(previous)] if attempts else None,
                event_range=[iso(min(o["event_time"] for o in ts)),iso(max(o["event_time"] for o in ts))] if ts else None,
                mean_response_ms=(sum(a["received_at"]-a["started_at"] for a in attempts)/len(attempts)/1000 if attempts and f.kind!="ws" else None),
                mean_event_age_s=(sum(o["received_at"]-o["event_time"] for o in ts)/len(ts)/1000000 if ts else None),
                duplicates=sum(a["duplicates"] for a in ok),returned_items=items,identity_local_rate=mapped/n if n else None,
                missing_event_time_rate=(n-len(ts))/n if n else None,future_timestamps=sum(o["event_time"]>o["received_at"] for o in ts),
                duplicate_rate=sum(a["duplicates"] for a in ok)/items if items else None,
                confirmed_zero_activity_bars=no_trades,missing_field_counts=missing_fields,
                freshness_status="可计算" if ts else "无法评估",
                gap_policy="尝试历史分钟线回补，残留缺分钟保留未知" if f.kind=="bars" else "原时点快照无法从本采集器补齐",
                interruptions=gaps,missing_bar_ranges=holes,last_error=next((a["detail"] for a in reversed(attempts) if a["detail"]),None),
                sample=dict(raw_id=observations[0]["raw_id"],hash=observations[0]["content_hash"],fields=json.loads(observations[0]["values_json"])) if n else None)
        sources={}
        for item in feeds.values():
            s=sources.setdefault(item["source"],dict(attempts=0,ok=0,failed=0,sample_rows=0,duplicates=0,returned_items=0))
            for k in ("attempts","ok","failed","sample_rows","duplicates","returned_items"): s[k]+=item[k]
        for s in sources.values():
            s["success_rate"]=s["ok"]/s["attempts"] if s["attempts"] else None
            s["duplicate_rate"]=s["duplicates"]/s["returned_items"] if s["returned_items"] else None
        result=dict(utc_day=str(day),asof=iso(end),sources=sources,feeds=feeds,
           unsupported={"RPC-solana/historic_state":"标准 getAccountInfo 未提供任意历史 slot 状态",
                        "OKX/FUTURES/funding":"交割合约没有永续资金费率"},
           unevaluated=["未独立验证的跨市场身份","缺少来源时间的响应新鲜度","未观测时段是否有成交"])
    folder=ROOT/"outputs"/"daily"
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/(str(day)+".json")
    temp=folder/(uuid.uuid4().hex+".tmp")
    temp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    os.replace(temp,target)
    return result

if __name__=="__main__": reports()
