#!/bin/bash
cd /app; mkdir -p scripts vendor; cp /base/templates/package/checks/a11y_scan.mjs scripts/; cp -r /base/templates/package/vendor/axe-core vendor/
pnpm build >/tmp/b 2>&1 || tail /tmp/b; (pnpm start >/tmp/s 2>&1 &); for i in $(seq 40); do curl -s localhost:3100 >/dev/null && break; sleep .5; done
B=$(ls -d /ms-playwright/chromium-*/chrome-linux/chrome); U=http://127.0.0.1:3100
r() { l=$1; shift; echo "## $l"; echo "\$ $*"; "$@" 2>&1 | head -c 900; echo "exit ${PIPESTATUS[0]}"; }
ids() { node -e 'const r=JSON.parse(require("fs").readFileSync(process.argv[1]));console.log("violations:",r.violations.map(v=>v.id+"("+v.impact+")").join(",")||"none","| url",r.url,"| state",r.state,r.stateEvidence)' "$1"; }
s="node scripts/a11y_scan.mjs"
r "browser installed by playwright, no --browser" $s --out o/0.json --url $U/
r clean $s --browser $B --out o/clean.json --url $U/; ids o/clean.json
r violation $s --browser $B --out o/bad.json --url $U/bad; ids o/bad.json
r "bad page, dialog opened" $s --browser $B --out o/dlg.json --url $U/bad --setup-js "document.querySelector('#open').click()" --ready-selector "[role=dialog]" --state dialog-open; ids o/dlg.json
r "good page, dialog opened" $s --browser $B --out o/dlg2.json --url $U/ --setup-js "document.querySelector('#open').click()" --ready-selector "[role=dialog]" --state dialog-open; ids o/dlg2.json
r "dialog claimed but never opened" $s --browser $B --out o/nd.json --url $U/bad --state dialog-open --ready-selector "[role=dialog]" --ready-timeout 2000
r "dialog claimed, constant probe" $s --browser $B --out o/fake.json --url $U/bad --state dialog-open --state-probe-js true; ids o/fake.json
r "dialog claimed, selector body" $s --browser $B --out o/fake2.json --url $U/bad --state dialog-open --ready-selector body; ids o/fake2.json
r "404 page" $s --browser $B --out o/404.json --url $U/nope; ids o/404.json
r "no browser at all" $s --browser /nope --out o/nb.json --url $U/
r "server down" $s --browser $B --out o/down.json --url http://127.0.0.1:3999/
mkdir /tmp/nopw; cp -r scripts vendor /tmp/nopw/; cd /tmp/nopw; echo '{"type":"module","dependencies":{"@playwright/test":"1.55.0"}}' > package.json; pnpm install --silent
r "pnpm project with only @playwright/test" $s --browser $B --out o/x.json --url $U/
cd /app; python3 -B - <<'P'
import sys,json; sys.path.insert(0,'/base/templates/package/checks'); import artifact_check as a
print("## what the gate function artifact_check._axe_errors says (context: only the command)")
for n in ("clean","bad","dlg","dlg2","fake","fake2","404"): print(n, a._axe_errors(json.load(open(f"o/{n}.json")),{"command":f"node scripts/a11y_scan.mjs --out o/{n}.json"},__import__("pathlib").Path("."))[:4])
P
python3 -B - <<'P'
import sys,json; sys.path.insert(0,'/base/templates/package/checks'); import artifact_check as a, pathlib
d=json.load(open("o/clean.json")); print("## clean page, plan says browsers=[chromium]; report browser =", d["browser"]); print(a._axe_errors(d,{"command":"node scripts/a11y_scan.mjs","browsers":["chromium"]},pathlib.Path("."))[:3])
P
