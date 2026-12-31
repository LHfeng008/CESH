from pathlib import Path as P
import sys,os,json,hashlib,sqlite3,time,datetime as dt,shutil,subprocess,re,contextlib
B=P('D:/CESH-2A');p=P('D:/ai/Crypto_Early_Signal_Hunter');t=P('D:/ai/touzi');q=t/p.name;w=t/'CESH_Windows_Lab_v0.2';y=t/'yaobi'
roots={'main':p,'lab':w,'yaobi':y,'copy':q,'legacy1':t/'CESH_Windows_Lab_v0.1','legacy2':t/'CESH_Whale_Lab_V2'}
def digest(f):
 with f.open('rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()
def now():return dt.datetime.now().astimezone().isoformat(timespec='seconds')
def save(f,x):f.write_text(json.dumps(x,ensure_ascii=False,indent=1),encoding='utf8')
def read(f):return f.read_text(encoding='utf-8-sig')
def ro(f):return sqlite3.connect(f.as_uri()+'?mode=ro',uri=True,timeout=4)
def tree(d):
 for folder,ds,fs in os.walk(d,onerror=lambda e:(_ for _ in ()).throw(e)):
  for n in fs:
   f=P(folder)/n
   if not f.resolve().is_relative_to(d):raise ValueError(f.name)
   yield f

def inspect(f):
 with contextlib.closing(sqlite3.connect(f.as_uri()+'?immutable=1&mode=ro',uri=True)) as c:
  if c.execute('pragma integrity_check').fetchall()!=[('ok',)]:raise ValueError(f)
  return {n:c.execute('select count(*) from "'+n.replace('"','""')+'"').fetchone()[0] for n, in c.execute("select name from sqlite_master where type='table'")}
def backup():
 stamp=dt.datetime.now().strftime('%Y%m%d-%H%M%S');folder=B/stamp;folder.mkdir()
 manifest={}
 for k,d in roots.items():
  for f in tree(d):
   db=f.suffix in ['.db','.sqlite','.sqlite3']
   if k not in ['main','lab','yaobi'] and (not db or 'backups' in f.parts):continue
   if f.name.endswith(('-shm','-wal','-journal')) or '.git' in f.parts and 'locks' in f.parts:continue
   path=k+'/'+f.relative_to(d).as_posix();dest=folder/'files'/path;dest.parent.mkdir(parents=True,exist_ok=True)
   if db:
    immutable=k=='copy' or 'backups' in f.parts
    wal=P(str(f)+'-wal')
    if immutable and wal.exists() and wal.stat().st_size:raise RuntimeError('active archived WAL')
    src=sqlite3.connect(f.as_uri()+'?mode=ro&immutable=1',uri=True) if immutable else ro(f)
    with contextlib.closing(src),contextlib.closing(sqlite3.connect(dest)) as out:
     src.backup(out,pages=512,sleep=.1)
    meta={'tables':inspect(dest),'time':now()}
   else:
    shutil.copy2(f,dest);meta={}
    if digest(f)!=digest(dest):raise RuntimeError(path)
   manifest[path]=dict(meta,size=dest.stat().st_size,sha256=digest(dest))
 save(folder/'manifest.json',manifest)
 (folder/'SHA256').write_text(digest(folder/'manifest.json'))
 shutil.copyfile(__file__,folder/'restore.py')
 print(stamp,len(manifest),sum('tables' in a for a in manifest.values()),flush=True)
 return folder
def restore(folder,out):
 if out.exists() or not out.resolve().is_relative_to(B.resolve()) or out.resolve().is_relative_to(folder.resolve()):raise ValueError('new isolated directory under D:/CESH-2A required')
 if digest(folder/'manifest.json')!=read(folder/'SHA256'):raise ValueError('manifest')
 out.mkdir()
 entries=json.loads(read(folder/'manifest.json'))
 for path,meta in entries.items():
  f=folder/'files'/path;dst=out/path
  if not dst.resolve().is_relative_to(out.resolve()) or not f.resolve().is_relative_to((folder/'files').resolve()):raise ValueError()
  dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dst)
  if digest(dst)!=meta['sha256'] or ('tables' in meta and inspect(dst)!=meta['tables']):raise ValueError(path)
 print('verified',len(entries),now())
if __name__=='__main__':
 if sys.argv[1:]==['backup'] and P(__file__).name=='backup.py':
  folder=backup();restore(folder,B/('restore-'+folder.name));(B/'verified').write_text(folder.name)
 elif len(sys.argv)==3 and sys.argv[1]=='restore':restore(P(__file__).resolve().parent,P(sys.argv[2]).resolve())
 else:sys.exit('restore.py restore D:/CESH-2A/<new-folder>')

