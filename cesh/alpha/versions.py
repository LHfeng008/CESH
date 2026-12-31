"""Local-only parameter changes. Snapshot before and after each edit."""
import argparse,contextlib,json,os,math,time
from .signal_store import CONFIG,STRATEGIES,settings,connect,lock

def update(key,version=None,values=None):
    with lock('parameters'),contextlib.closing(connect()) as c:
        with c:
            cfg=settings(c)
        original=CONFIG.read_bytes()
        data=json.loads(original.decode('utf-8-sig'))
        params=data[key]['parameters']
        if version:
            row=c.execute('select params from versions where id=? and version=?',(key,version)).fetchone()
            if not row:raise ValueError('unknown version')
            values=json.loads(row[0])['parameters']
            if values.keys()!=params.keys():raise ValueError('different schema')
        for name,value in values.items():
            if name not in params or type(value) not in (float,int) or not math.isfinite(value) or value<=0:
                raise ValueError('invalid parameter')
            if type(params[name])==int and type(value)!=int:raise ValueError('integer required')
            params[name]=value
        if key=='AH04' and not (params['wave']>=.15 and params['breakout']>=1.5 and 4<=params['min_box']<=params['max_box']<=8):
            raise ValueError('outside second wave limits')
        if CONFIG.read_bytes()!=original:raise RuntimeError('concurrent edit')
        tmp=CONFIG.with_suffix('.'+str(time.time_ns())+'.tmp')
        tmp.write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode())
        os.replace(tmp,CONFIG)
        with c:return settings(c)[key]['version']

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('key',choices=list(STRATEGIES))
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--restore')
    group.add_argument('--parameters',type=json.loads)
    args=parser.parse_args()
    if args.restore or args.parameters:
        print(update(args.key,args.restore,args.parameters))
    else:
        with contextlib.closing(connect(ro=True)) as c:
            for row in c.execute('select version,created,params from versions where id=? order by created',(args.key,)):
                print(row[0],row[1],json.loads(row[2])['parameters'])
if __name__=='__main__':main()
