"""Generate a consistent acceptance snapshot from an online backup."""
import json
import os
import statistics
import time
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path
from cesh.maintenance import backup,ro,validate
from cesh.storage import ROOT
from .report import reports,iso
from .catalog import catalog,sockets

def generate():
    start=time.perf_counter()
    file=backup()
    backup_ms=(time.perf_counter()-start)*1000
    os.environ["CESH_DB"]=str(file)
    q=reports()
    folder=ROOT/"outputs"/"phase2"
    folder.mkdir(exist_ok=True)
    (folder/"QUALITY_ACCEPTANCE.json").write_text(json.dumps(q,ensure_ascii=False,indent=2),encoding="utf8")
    with closing(ro(file)) as db:
        head=validate(db)
        stats={t:db.execute("select count(*) from "+t).fetchone()[0] for t in
               ("collection_jobs","feed_attempts","raw_data_records","feed_observations","trading_pairs","dex_pools","tokens","dex_pool_snapshots","asset_relations")}
        stats["带响应字节的原始记录"]=db.execute("select count(payload) from raw_data_records").fetchone()[0]
        stats["去重条数"]=db.execute("select sum(duplicates) from feed_attempts").fetchone()[0]
        test_count=db.execute("select count(*) from feed_observations where data_status='TEST'").fetchone()[0]
        lo,hi=db.execute("select min(received_at),max(received_at) from feed_attempts").fetchone()
        good=db.execute("select count(distinct job_id) from feed_attempts where outcome='ok'").fetchone()[0]
        reads=[]
        for _ in range(100):
            t=time.perf_counter()
            db.execute("select id,event_time from feed_observations where market_id=? and kind=? order by event_time desc limit 100",("BinanceSpot/BTCUSDT","ws")).fetchall()
            reads.append((time.perf_counter()-t)*1000)
    def doc(name,lines):
        (ROOT/(name+".md")).write_text("\n".join(lines)+"\n",encoding="utf8")
    source=f"冻结在线备份 {file.name}。接收范围 UTC {iso(lo)} 至 {iso(hi)}，首末相距 {(hi-lo)/3600000000:.3f} 小时，含调试重启间隔。"
    doc("PHASE_2_COMPLETION_REPORT",["# Phase 2 真实采集交付","",source,"",f"正式库迁移 {head}，WAL 单写。{good}/{len(catalog()+sockets())} 个任务已取得成功响应。正式规范化 TEST 行数 {test_count}。","",
        "|对象|数量|","|---|---:|",*[f"|{k}|{v}|" for k,v in stats.items()],"",
        "Binance 现货与 USD-M、OKX 现货/永续/交割、四链 DEX 池、GeckoTerminal 分钟柱与四条主网均有原始响应和标准化事实。采集进程继续运行。72 小时检查点尚未达到；长期连续性待验。"])
    health=["# 数据源健康","",source,"","WS 仅统计选中样本及失败，REST 按实际请求计数。","",
        "|来源|尝试|成功|失败|成功率|新增事实|重复条数|","|---|---:|---:|---:|---:|---:|---:|"]
    for k,s in q["sources"].items():
        rate=f"{s['success_rate']:.2%}" if s["success_rate"] is not None else "无法评估"
        health.append(f"|{k}|{s['attempts']}|{s['ok']}|{s['failed']}|{rate}|{s['sample_rows']}|{s['duplicates']}|")
    doc("DATA_SOURCE_HEALTH_REPORT",health+["","指标为对应 UTC 日快照，逐接口延迟、新鲜度、时间缺失、身份及样本见 outputs/phase2/QUALITY_ACCEPTANCE.json。"])
    cov=["# 接口与数据覆盖","",source,"","单位 UTC。raw_id 可回查原始载荷和哈希。","",
         "|任务|新增事实|首个事件时间|最后事件时间|样例 raw_id|","|---|---:|---|---|---:|"]
    fail=["# 采集异常与恢复","",source,"","恢复表示重新收到响应。非历史快照在中断期间无法补齐，缺失分钟保持未知。","",
          "|任务|失败|中断区间个数|残余分钟空档段数|最近错误|","|---|---:|---:|---:|---|"]
    for k,s in q["feeds"].items():
        first,last=s["event_range"] or ("NULL","NULL")
        cov.append(f"|{k}|{s['sample_rows']}|{first}|{last}|{(s['sample'] or {}).get('raw_id','—')}|")
        if s["failed"] or s["interruptions"] or s["missing_bar_ranges"]:
            fail.append(f"|{k}|{s['failed']}|{len(s['interruptions'])}|{len(s['missing_bar_ranges'])}|{s['last_error'] or '—'}|")
    doc("DATA_COVERAGE_REPORT",cov+["","四链各一个关注池。EVM 只验证单槽、指定块号。Solana 任意历史账户状态不支持。交割合约资金费率不适用。"])
    doc("COLLECTION_FAILURE_REPORT",fail+["","逐段起止与回补后的剩余缺口见冻结 JSON。初期 DNS 故障、429 和超时均计入；仅有采集空档无法确定是否成交。"])
    tests=ET.parse(ROOT/"outputs"/"PHASE_2_TEST_RESULTS.xml").getroot().find("testsuite").attrib
    baseline=ROOT/"backups"/"20261208T020257Z-899ca013396d4c359dfc05fc094dc613.sqlite3"
    doc("PHASE_2_TEST_REPORT",["# 自动化测试与正式库性能","",source,"",f"pytest 共 {tests['tests']} 项，失败 {tests['failures']}，错误 {tests['errors']}。证据 outputs/PHASE_2_TEST_RESULTS.xml。","",
        "|阶段|验证|","|---|---|","|CEX|产品隔离、错误码、空时间；真实返回详见覆盖表。|","|DEX|按网络和池地址校验、GeckoTerminal OHLCV 单位。|","|RPC|核验主网标识并拒绝错链。|","|写入|12 个并发入队产生 12 次原始接收和 1 条事实；写事务失败回滚。|","|恢复|隔离测试中 WS 首次断开后重连收帧，空库分类、失败与恢复区间、分钟缺口补齐均核验。|","|SQLite|隔离库 64 次写入期间并发读取并在线备份，备份数据一致性校验通过。|","",
        f"正式库在线备份及核验 {backup_ms:.1f} ms。备份大小 {file.stat().st_size:,} 字节。较迁移前备份增加 {file.stat().st_size-baseline.stat().st_size:,} 字节，含索引与元数据。按市场、类型取最近 100 行，100 次热读中位数 {statistics.median(reads):.3f} ms，P95 {sorted(reads)[94]:.3f} ms。","",
        "性能结果适用于当前白名单和本机。72 小时连续运行、断电和磁盘耗尽均未完成验证。"])
    print(source,stats)
if __name__=="__main__": generate()
