import sys,json
sys.path.insert(0,sys.argv[1]+"/templates/package/checks")
import verify_skill as v
r=[]; v.step0_probes(r)
for x in r: print(x["status"],x["step"],"\n   ",x["detail"])
sys.exit(any(x["status"]!="PASS" for x in r))
