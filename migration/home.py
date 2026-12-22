from pathlib import Path
import sys,os,shutil,subprocess,socket
root=Path(__file__).resolve().parents[1]
def run(*args,d=root):
    subprocess.run(args,cwd=d,check=True)
def git(*args):
    return subprocess.check_output(['git',*args],cwd=root,text=True).strip()
def python(d):
    return d/'.venv/Scripts/python.exe'
if __name__=='__main__':
    if sys.version_info[:2]!=(3,12):sys.exit('Use Windows Python 3.12 x64.')
    mode=sys.argv[1]
    if mode=='setup':
        for name,key in [('.','main'),('control_center','center'),('hedge_fund_pro','pro')]:
            d=root/name
            if not python(d).exists():run(sys.executable,'-m','venv',d/'.venv')
            run(python(d),'-m','pip','install','--only-binary=:all:','-r',root/'migration'/(key+'.lock'))
            run(python(d),'-m','pip','check')
        for name in ['control_center','hedge_fund_pro','top_bottom']:
            d=root/name
            run('npm.cmd','ci','--ignore-scripts','--no-audit','--no-fund',d=d)
            if name!='top_bottom':run('npm.cmd','run','build',d=d)
        if not (root/'config.toml').exists():shutil.copyfile(root/'migration/home.toml',root/'config.toml')
        for d in ['data','logs','backups','outputs','top_bottom/state','control_center/state']:(root/d).mkdir(exist_ok=True)
    elif mode=='center':
        if os.getenv('CESH_DB'):sys.exit('Unset CESH_DB before starting the home copy.')
        d=root/'control_center'
        if not (d/'dist/index.html').is_file() or not python(d).exists():sys.exit('Run Setup-Home.cmd first.')
        with socket.socket() as s:s.bind(('127.0.0.1',8765))
        print('http://127.0.0.1:8765   Ctrl+C to stop',flush=True)
        run(python(d),'app.py',d=d)
    elif mode=='update':
        b=Path(sys.argv[2]).resolve(strict=True)
        if git('status','--porcelain') or git('branch','--show-current')!='main':sys.exit('Require clean main branch.')
        run('git','bundle','verify',b)
        run('git','fetch','--no-tags',b,'refs/heads/main')
        run('git','merge-base','--is-ancestor','HEAD','FETCH_HEAD')
        run('git','merge','--ff-only','FETCH_HEAD')
    else:sys.exit('Unknown command')
