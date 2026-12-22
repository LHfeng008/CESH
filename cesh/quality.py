import json
import uuid
from decimal import Decimal, InvalidOperation
from .storage import CONFIG, insert, now, rows
from .records import SNAPSHOTS, resolve

RULES = ("duplicate","timestamp","missing","delay","numeric","identity","source","gap","job_failure","recovery")

def inspect(db, at=None):
    at = now() if at is None else at
    run = uuid.uuid4().hex
    counts = dict.fromkeys(RULES,0)
    def issue(rule, table, ident, detail):
        counts[rule] += 1
        insert(db,"data_quality_checks",run_id=run,recorded_at=at,rule=rule,entity=table,entity_id=ident,detail=detail)
    raw_table = "raw_data_records"
    for r in rows(db,"""SELECT id FROM (SELECT id,row_number() OVER
        (PARTITION BY source,endpoint,asset,event_time,content_hash ORDER BY id) AS n
        FROM raw_data_records WHERE content_hash IS NOT NULL) WHERE n>1"""):
        issue("duplicate",raw_table,r["id"],"重复载荷与事件键；保留每次接收")
    for r in db.exec_driver_sql("SELECT * FROM raw_data_records").mappings():
        ident = r["id"]
        if any(not r[k] for k in ("source","endpoint")):
            issue("source",raw_table,ident,"缺来源或端点")
        missing = [k for k in ("payload","event_time","source_time","asset") if r[k] is None]
        if missing:
            issue("missing",raw_table,ident,",".join(missing))
        times = [r[k] for k in ("event_time","source_time") if r[k] is not None]
        if any(t<0 or t>r["received_at"] for t in times) or not 0<=r["received_at"]<=r["recorded_at"]<=at:
            issue("timestamp",raw_table,ident,"来源、本机接收或写入时间异常")
        ref = r["source_time"] if r["source_time"] is not None else r["event_time"]
        if ref is not None and r["received_at"]-ref>CONFIG["quality"]["max_delay_seconds"]*1000000:
            issue("delay",raw_table,ident,"超过配置的来源到接收延迟")
    for table,(key,metrics) in SNAPSHOTS.items():
        for r in db.exec_driver_sql(f"SELECT * FROM {table}").mappings():
            for m in metrics:
                if r[m] is None:
                    issue("missing",table,r["id"],m)
                    continue
                try:
                    d = Decimal(r[m])
                    valid = d.is_finite() and d>=0 and (m!="price" or d>0)
                except InvalidOperation:
                    valid = False
                if not valid:
                    issue("numeric",table,r["id"],m)
            if table=="market_snapshots" and r["event_time"] is not None:
                if resolve(db,r[key],"base",r["event_time"],r["recorded_at"]) is None:
                    issue("identity",table,r["id"],"快照写入时缺已验证的基础资产映射")
    for j in rows(db,"SELECT * FROM collection_jobs WHERE starts_at<=:at",at=at):
        stop = min(at,j["ends_at"]) if j["ends_at"] is not None else at
        step = j["cadence_seconds"]*1000000
        # Only completed cadence buckets; multiple records in a bucket count once.
        expected = (stop-j["starts_at"])//step
        occupied = rows(db,"""SELECT count(DISTINCT ((received_at-:start)/:step)) AS n FROM raw_data_records
            WHERE job_id=:job AND received_at>=:start AND received_at<:end AND status!='error'
            AND source=:source AND endpoint=:endpoint AND asset=:asset AND payload IS NOT NULL""",
            start=j["starts_at"],end=j["starts_at"]+expected*step,step=step,job=j["id"],
            source=j["source"],endpoint=j["endpoint"],asset=j["asset"])[0]["n"]
        if occupied<expected:
            issue("gap","collection_jobs",j["id"],f"应有 {expected} 个接收窗口，有效 {occupied} 个")
        table = j["snapshot_table"]
        if table in SNAPSHOTS:
            actual = rows(db,f"""SELECT count(DISTINCT ((s.event_time-:start)/:step)) n
                FROM {table} s JOIN raw_data_records r ON r.id=s.raw_id
                WHERE r.job_id=:job AND r.source=:source AND r.endpoint=:endpoint AND r.asset=:asset
                AND r.status!='error' AND s.event_time>=:start AND s.event_time<:end
                AND s.recorded_at<=:at""",job=j["id"],source=j["source"],endpoint=j["endpoint"],
                asset=j["asset"],start=j["starts_at"],end=j["starts_at"]+expected*step,step=step,at=at)[0]["n"]
            if actual<expected:
                issue("gap","collection_jobs",j["id"],f"{table} 快照事件窗口应有 {expected} 个，实有 {actual} 个")
        failed = False
        for log in rows(db,"SELECT * FROM collection_logs WHERE job_id=:id AND recorded_at<=:at ORDER BY recorded_at,id",id=j["id"],at=at):
            if log["status"]=="failed":
                failed = True
                issue("job_failure","collection_logs",log["id"],log["detail"] or "失败")
            elif failed:
                issue("recovery","collection_logs",log["id"],"任务恢复响应，历史窗口缺口另计")
                failed = False
        if failed:
            issue("recovery","collection_jobs",j["id"],"尚未恢复")
    insert(db,"system_events",recorded_at=at,kind="quality_run",detail=json.dumps(dict(run_id=run,counts=counts)))
    return dict(run_id=run,counts=counts,raw_records=rows(db,"SELECT count(*) n FROM raw_data_records")[0]["n"])
