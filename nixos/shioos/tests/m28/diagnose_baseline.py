import importlib.util,sys,os,json,time,platform
from pathlib import Path
d=Path('/opt/shioos/bin/shioctl-actions').resolve().parent
s=importlib.util.spec_from_file_location("shio_proc",d/'processes.py')
p=importlib.util.module_from_spec(s); s.loader.exec_module(p)
cfg=json.loads((d/'config.json').read_text())
jobs=p.Processes({'fixed-sort':(cfg['sort'],'-u')},{})
for n in range(2):
    started=time.monotonic()
    try:
        child=jobs._spawn(jobs._recipes['fixed-sort'],'recipe')
        print("SHIO_DIAG",n,"handshake_ms",round((time.monotonic()-started)*1000),jobs._collect(child,'fixed-sort',b'b\na\nb\n'),flush=True)
    except Exception as e:
        print("SHIO_DIAG",n,type(e).__name__,getattr(e,'errno',None),str(e),round((time.monotonic()-started)*1000),flush=True)
print("SHIO_DIAG",platform.machine(),os.getuid(),flush=True)
