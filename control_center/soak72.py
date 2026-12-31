"""Consecutive 72-hour observations. Does not change source services."""
import time,json,sys,shutil,urllib.request,psutil,msvcrt,os
from quality import db,CORE,ms,ROOT,LAB,YA
S=ROOT/'control_center/state/phase2b'
def record(since,previous):
    now=ms()
    with db(CORE) as c:
        n,ok=c.execute("select count(*),sum(outcome='ok') from feed_attempts where received_at>? and received_at<=?",(since*1000,now*1000)).fetchone()
        jobs=c.execute("select id,cadence_seconds from collection_jobs where name like '%/bars' and ends_at is null and starts_at<?",(since*1000,)).fetchall()
        missed=sum(not c.execute("select 1 from feed_attempts where job_id=? and outcome='ok' and received_at between ? and ? limit 1",(j,(now-(sec+30)*1000)*1000,now*1000)).fetchone() for j,sec in jobs)
    info=dict(at=now,cpu=psutil.cpu_percent(),ram=psutil.virtual_memory().percent,free=shutil.disk_usage(ROOT).free,attempts=n,ok=ok if n else None,success=ok/n if n else None,missing=missed/len(jobs) if jobs else None,job_count=len(jobs))
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8766/health',timeout=10) as response:data=json.load(response)['modules']
        ids={a['module_id']:[p['pid'] for p in a['processes']] for a in data if a['category']=='service'}
        info.update(pids=ids,exits=sum(len(set(v)-set(ids.get(k,[]))) for k,v in previous.items()),duplicates=sum(len(x)>1 for x in ids.values()),faults=[a['module_id'] for a in data if a['status']=='red'])
    except Exception as e:info['health_error']=type(e).__name__
    for label,f,field,match in [('restarts',S/'operator.jsonl','at','restart'),('write_errors',ROOT/'logs/phase2_1_events.jsonl','utc_us','write_failure')]:
        if f.exists():
            with f.open('rb') as h:
                h.seek(max(0,f.stat().st_size-262144))
                data=h.readlines()
            count=0
            for l in data:
                try:r=json.loads(l)
                except ValueError:continue
                if since<r.get(field,0)/(1000 if field=='utc_us' else 1)<=now and r.get('event',r.get('kind'))==match:count+=1
            info[label]=count
    return info
def run():
    S.mkdir(exist_ok=True,parents=True)
    with (S/'soak.lock').open('a+b') as f:
        f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        start=time.monotonic();last=ms()-60000;ids={};psutil.cpu_percent()
        file=S/('soak-'+str(ms())+'.jsonl')
        for i in range(4321):
            time.sleep(max(0,start+60*i-time.monotonic()))
            if (S/('end-'+str(os.getpid()))).exists():break
            try:r=record(last,ids)
            except Exception as e:r={'at':ms(),'failure':type(e).__name__}
            last=r['at'];ids=r.get('pids',ids)
            with file.open('a',encoding='utf8') as h:h.write(json.dumps(dict(r,index=i,pid=os.getpid()))+'\n')
if __name__=='__main__':run()

