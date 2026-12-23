import sys,traceback
sys.path.insert(0,"/private/tmp/eng/step0/mac/new/templates/package/checks")
import verify_skill as v
r=[]
try: getattr(v,sys.argv[1])(r)
except BaseException as e: print("CRASH",sys.argv[1],repr(e)[:300], traceback.extract_tb(e.__traceback__)[1])
for x in r:
    if x["status"]!="PASS": print(x["status"],x["step"],str(x["detail"])[:500])
print("done",sys.argv[1],len(r),"steps")
