"""Explicit task events are the authority; JSON files are atomic projections."""
import argparse
import contextlib
import hashlib
import json
import msvcrt
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state"
STATES = {"IDLE", "RUNNING", "BLOCKED", "TESTING", "COMPLETED", "FAILED", "WAITING_APPROVAL"}
STEPS = ["审计项目与保护边界", "创建独立目录与环境", "实现只读监控后端", "实现任务协议", "开发 React 控制台", "接入真实数据与日志", "验收测试与运行文档"]

def utc():
    return datetime.now(timezone.utc).isoformat()

def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)

@contextlib.contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "protocol.lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

def read_events(folder=STATE):
    path = folder / "TASK_EVENTS.jsonl"
    if not path.exists():
        return []
    events = []
    previous = ""
    for line in path.read_text(encoding="utf8").splitlines():
        event = json.loads(line)
        body = {k: v for k, v in event.items() if k != "hash"}
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if event["hash"] != digest or event["previous_hash"] != previous or event["seq"] != len(events)+1:
            raise ValueError("任务事件哈希链或序号损坏")
        events.append(event)
        previous = digest
    return events

def project(events, folder):
    status = events[-1]["snapshot"]
    atomic(folder / "TASK_STATUS.json", status)
    atomic(folder / "TASK_PLAN.json", {"task_id": status["task_id"], "steps": status["plan"]})
    atomic(folder / "TASK_BLOCKERS.json", {"task_id": status["task_id"], "blockers": status["blockers"]})
    atomic(folder / "TASK_ARTIFACTS.json", {"task_id": status["task_id"], "artifacts": status["artifacts"], "test_results": status["test_results"]})

def record(event_id, message, patch, folder=STATE):
    with locked(folder):
        events = read_events(folder)
        found = next((e for e in events if e["event_id"] == event_id), None)
        if found:
            if found["message"] != message or found["patch"] != patch:
                raise ValueError("重复 event_id 的内容发生变化")
            project(events, folder)
            return found
        if not events or patch.get("task_id") != events[-1]["task_id"] and "task_id" in patch:
            required = {"task_id","task_name","phase","plan"}
            if not required <= patch.keys():
                raise ValueError("新任务缺少身份或步骤计划")
            status = dict(started_at=utc(),status="RUNNING",completed_steps=[],blockers=[],
                          modified_files=[],test_results=[],artifacts=[],current_step="")
            status.update(patch)
        else:
            status = dict(events[-1]["snapshot"])
            allowed = {"status","completed_steps","blockers","modified_files","test_results","artifacts","current_step"}
            if set(patch)-allowed:
                raise ValueError("只能更新任务状态字段")
            status.update(patch)
        if status["status"] not in STATES or not status["plan"]:
            raise ValueError("非法状态或空计划")
        completed = status["completed_steps"]
        if len(set(completed)) != len(completed) or set(completed)-set(status["plan"]):
            raise ValueError("完成步骤必须来自计划且不重复")
        if status["status"] in {"COMPLETED","WAITING_APPROVAL"} and (len(completed)!=len(status["plan"]) or not status["test_results"] or not status["artifacts"]):
            raise ValueError("交付状态需要全部步骤、测试结果和文件")
        status["updated_at"] = utc()
        status["pending_steps"] = [s for s in status["plan"] if s not in completed]
        status["progress_percent"] = round(100*len(completed)/len(status["plan"]),1)
        event = dict(seq=len(events)+1,event_id=event_id,task_id=status["task_id"],at=utc(),
                     module="task",level="ERROR" if status["status"]=="FAILED" else "INFO",
                     message=message,patch=patch,snapshot=status,previous_hash=events[-1]["hash"] if events else "")
        event["hash"] = hashlib.sha256(json.dumps(event,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with (folder / "TASK_EVENTS.jsonl").open("a",encoding="utf8") as handle:
            handle.write(json.dumps(event,ensure_ascii=False)+"\n")
            handle.flush()
            os.fsync(handle.fileno())
        project(events+[event],folder)
        return event

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("event_id")
    parser.add_argument("message")
    parser.add_argument("patch",type=Path)
    args=parser.parse_args()
    result=record(args.event_id,args.message,json.loads(args.patch.read_text(encoding="utf8")))
    print(result["hash"])
