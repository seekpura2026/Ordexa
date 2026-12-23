import sys,json,tempfile
from pathlib import Path
sys.path.insert(0,"/work/templates/package/checks")
import verify_skill as v, host_evidence as h
if sys.argv[1]=="off": 
    src=Path(h.__file__); src.write_text(src.read_text().replace("    drop_bytecode(root)\n","",1))
for i in range(int(sys.argv[2])):
    with tempfile.TemporaryDirectory() as td:
        r=Path(td)/"e"; r.mkdir()
        try: v.e2e_build(r); o=v.e2e_run(r)
        except Exception as e: print(sys.argv[1],i,"EXC",repr(e)[:300],flush=True); continue
        bad={k:o[k] for k in o if isinstance(o[k],int) and o[k]}; codes={t:o[t] for t in("T00","T01","T02")}
        print(sys.argv[1],i,"OK" if not bad and all(x==0 for c in codes.values() for y in c.values() for x in (y if isinstance(y,list) else [y]) if isinstance(x,int)) else "FAIL",bad,flush=True)
        if bad: print({t:{k:(x if isinstance(x,(int,list)) else str(x)[:600]) for k,x in c.items()} for t,c in codes.items()}); [print(k,o[k+"_out"][:900]) for k in bad if k+"_out" in o]
