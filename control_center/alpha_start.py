"""Local launcher for the research scheduler. No account access."""
from operator_local import ROOT,CC,identity
import subprocess,sys,time,os,msvcrt

def active(folder):
    with (folder/'scanner.lock').open('a+b') as f:
        try:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            return True
        msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
    return False

def main():
    identity()
    folder=CC/'state'/'alpha'
    folder.mkdir(exist_ok=True,parents=True)
    stop=folder/'stop.request'
    if sys.argv[1:]==['stop']:
        stop.touch()
        print('stop requested after active scan')
        return
    if active(folder):
        print('Alpha scanner already running')
        return
    if stop.exists():
        if sys.argv[1:]!=['resume']:
            print('Alpha scanner paused')
            return
        os.replace(stop,folder/('resumed-'+str(time.time_ns())))
    with (folder/'scanner.log').open('ab') as log:
        p=subprocess.Popen([ROOT/'.venv/Scripts/python.exe','-B','-m','cesh.alpha.scheduler'],
           cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=log)
        for _ in range(60):
            time.sleep(.2)
            if active(folder):
                print('Alpha scanner ready')
                return
            if p.poll() is not None:break
    raise SystemExit('Alpha scanner failed to start')
if __name__=='__main__':main()
