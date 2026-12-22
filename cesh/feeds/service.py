import argparse
import asyncio
import json
import msvcrt
import os
import time
from contextlib import closing
from dataclasses import replace
from datetime import datetime,timezone
from pathlib import Path
from .network import connect_host,fetch
from urllib.parse import urlsplit,parse_qsl,urlencode,urlunsplit
from websockets.asyncio.client import connect
from cesh.storage import ROOT,path,now
from cesh.maintenance import ro,backup
from .catalog import catalog,sockets
from .repository import Repository

def backoff(failures):
    return min(900,2**min(failures,9))

class Service:
    def __init__(self):
        self.repo=Repository()
        self.queue=asyncio.Queue(128)
        self.locks={}
        self.next_request={}
        self.heights={}
        self.stop=asyncio.Event()
        self.eth_fallback_until=0
        self.cooldowns={}
        self.cache_until={}

    async def maintenance(self):
        from .report import reports
        started=time.monotonic()
        next_backup=started+86400
        checkpoint=False
        while not self.stop.is_set():
            result=await asyncio.to_thread(reports)
            elapsed=time.monotonic()-started
            if elapsed>=72*3600 and not checkpoint:
                target=ROOT/"outputs"/("SOAK_72H_"+str(now())+".json")
                with target.open("x",encoding="utf8") as out:
                    json.dump({"process_uptime_seconds":elapsed,"latest_day":result,
                               "daily_reports":"outputs/daily"},out,ensure_ascii=False)
                checkpoint=True
            if time.monotonic()>=next_backup:
                await asyncio.to_thread(backup)
                next_backup=time.monotonic()+86400
            await self.sleep(300)

    async def writer(self):
        while True:
            entry=await self.queue.get()
            if entry is None: return
            args,future=entry
            try:
                result=await asyncio.to_thread(self.repo.write,*args)
                if not future.done(): future.set_result(result)
            except Exception as e:
                from .soak import log_event
                log_event("write_failure",error=repr(e),job=args[0].key,transaction="aborted")
                if not future.done(): future.set_exception(e)

    async def save(self,*args):
        fut=asyncio.get_running_loop().create_future()
        await self.queue.put((args,fut))
        return await fut

    async def sleep(self,seconds):
        try: await asyncio.wait_for(self.stop.wait(),timeout=max(0.01,seconds))
        except TimeoutError: pass

    async def request(self,f,url):
        lock=self.locks.setdefault(f.source,asyncio.Lock())
        async with lock:
            if time.monotonic()<self.cache_until.get((f.key,url),0):
                return "cached"
            await self.sleep(self.next_request.get(f.source,0)-time.monotonic())
            if self.stop.is_set(): return "stopped"
            if f.source=="RPC-ethereum" and time.monotonic()<self.eth_fallback_until:
                url="https://eth.drpc.org"
            start=now()
            payload,error,retry=await asyncio.to_thread(fetch,f,url)
            received=now()
            if f.source=="RPC-ethereum" and error and url==f.url:
                self.eth_fallback_until=time.monotonic()+1800
            if f.source=="GeckoTerminal":
                if error=="HTTP 429":
                    count=self.cooldowns.get(f.source,0)+1
                    self.cooldowns[f.source]=count
                    retry=max(retry,min(3600,120*2**min(count-1,5)))
                elif error is None:
                    self.cooldowns[f.source]=0
            self.next_request[f.source]=time.monotonic()+max(15 if f.source=="GeckoTerminal" else .35,retry)
        label=url if not f.body else url+" "+json.dumps(f.body,separators=(",",":"))
        outcome=await self.save(f,start,received,payload,label,error)
        if outcome=="ok" and f.kind=="height":
            self.heights[f.market]=json.loads(payload)["result"]
        if outcome=="ok" and f.source=="GeckoTerminal":
            self.cache_until[(f.key,url)]=time.monotonic()+min(120,f.cadence)
        return outcome

    def oldest_missing(self,f):
        with closing(ro(path())) as db:
            row=db.execute("""SELECT min(o.event_time),max(o.event_time) FROM feed_observations o JOIN collection_jobs j ON j.id=o.job_id
                WHERE j.name=?""",(f.key,)).fetchone()
            if row[0] is None: return None
            gap=db.execute("""SELECT min(t+60000000) FROM (SELECT t,lead(t) OVER(ORDER BY t) AS next FROM
                (SELECT DISTINCT o.event_time t FROM feed_observations o JOIN collection_jobs j ON j.id=o.job_id WHERE j.name=?))
                WHERE next-t>60000000""",(f.key,)).fetchone()[0]
            return gap or (row[1]+60000000 if now()-row[1]>360000000 else None)

    async def poll(self,f):
        failures=0
        if f.source=="GeckoTerminal":
            group=[x.key for x in catalog() if x.source==f.source]
            await self.sleep(group.index(f.key)*15)
        while not self.stop.is_set():
            current=f
            if f.kind=="historic_state":
                height=self.heights.get(f.market)
                if not height:
                    await self.sleep(3)
                    continue
                params=[*f.body["params"][:2],hex(max(0,int(height,16)-12))]
                current=replace(f,body={**f.body,"params":params})
            outcome=await self.request(current,f.url)
            if f.kind=="bars" and outcome=="ok":
                missing=self.oldest_missing(f)
                if missing:
                    parts=urlsplit(f.url)
                    q=dict(parse_qsl(parts.query))
                    if f.source.startswith("Binance"):
                        q.update(startTime=missing//1000,limit=100)
                    elif f.source=="OKX":
                        parts=parts._replace(path="/api/v5/market/history-candles")
                        q.update(after=min(now()//1000,missing//1000+100*60000),limit=100)
                    else: q.update(before_timestamp=min(now()//1000000,missing//1000000+100*60),limit=100)
                    await self.request(f,urlunsplit(parts._replace(query=urlencode(q))))
            failures=0 if outcome in ("ok","cached") else failures+1
            await self.sleep(f.cadence if not failures else max(60 if f.source=="RPC-ethereum" else 7,backoff(failures)))

    async def ws(self,f):
        failures=0
        while not self.stop.is_set():
            start=now()
            try:
                peer=await asyncio.to_thread(connect_host,urlsplit(f.url).hostname)
                async with connect(f.url,host=peer,proxy=None,open_timeout=12,ping_interval=20,ping_timeout=20,close_timeout=2) as ws:
                    if f.source=="OKX":
                        await ws.send(json.dumps({"op":"subscribe","args":[{"channel":"tickers","instId":f.market}]}))
                    last=0
                    while not self.stop.is_set():
                        frame=await asyncio.wait_for(ws.recv(),timeout=45)
                        received=now()
                        if isinstance(frame,str): frame=frame.encode()
                        if f.source=="OKX" and json.loads(frame).get("event")=="subscribe": continue
                        if received-last<f.cadence*1000000: continue
                        outcome=await self.save(f,start,received,frame,f.url,None)
                        if outcome!="ok": raise ValueError("invalid WS frame")
                        failures=0
                        last=start=received
            except Exception as e:
                await self.save(f,start,now(),None,f.url,type(e).__name__+": "+str(e))
                failures+=1
                await self.sleep(backoff(failures))

    async def run(self,seconds):
        from .report import reports
        with closing(ro(path())) as db:
            if db.execute("pragma journal_mode").fetchone()[0]!="wal": raise RuntimeError("WAL required")
        writer=asyncio.create_task(self.writer())
        tasks=[asyncio.create_task(self.poll(f)) for f in catalog()]+[asyncio.create_task(self.ws(f)) for f in sockets()]
        tasks.append(asyncio.create_task(self.maintenance()))
        begin=time.monotonic()
        from .soak import log_event
        last_beat=0
        day=datetime.now(timezone.utc).date()
        try:
            while not (ROOT/"logs"/"feeds.stop").exists() and (not seconds or time.monotonic()-begin<seconds):
                for t in tasks:
                    if t.done(): t.result()
                if time.monotonic()-last_beat>=30:
                    log_event("heartbeat",queue=self.queue.qsize(),workers=len(tasks))
                    last_beat=time.monotonic()
                today=datetime.now(timezone.utc).date()
                if day!=today:
                    await asyncio.to_thread(reports,day)
                    day=today
                await asyncio.sleep(1)
        finally:
            self.stop.set()
            for t in tasks: t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            await self.queue.put(None)
            await writer
            reports(day)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--seconds",type=int,default=0)
    a=p.parse_args()
    (ROOT/"logs").mkdir(exist_ok=True)
    with (ROOT/"logs"/"feeds.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        (ROOT/"logs"/"feeds.stop").unlink(missing_ok=True)
        with closing(__import__("sqlite3").connect(path())) as db:
            db.execute("pragma journal_mode=WAL")
        ready=ROOT/"logs"/"feeds.ready"
        ready.write_text(str(os.getpid()))
        from .soak import log_event
        log_event("start")
        try: asyncio.run(Service().run(a.seconds))
        finally:
            log_event("stop")
            ready.unlink(missing_ok=True)

if __name__=="__main__": main()
