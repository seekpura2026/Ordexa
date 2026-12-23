"""test history guard, journal, native inventory, secret check, runner timeout - on the Node project."""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path
CH = Path("/base/templates/package/checks"); sys.dont_write_bytecode = True; sys.path.insert(0, str(CH))
R = Path(f"/work/misc-{sys.argv[1]}"); shutil.rmtree(R, ignore_errors=True); R.mkdir()
def sh(c, show=300):
    p = subprocess.run(c, shell=True, cwd=R, text=True, capture_output=True); o = (p.stdout+p.stderr).strip()
    if show: print(f"$ {c.replace(str(CH), 'checks')}\n  exit {p.returncode}: {o[:show]}")
    return o
def app():
    for p in ("app", "src", "tests", "package.json", "pnpm-lock.yaml", "tsconfig.json", "vitest.config.ts", "playwright.config.ts"):
        s = Path("/app")/p; (shutil.copytree if s.is_dir() else shutil.copy)(s, R/p)
    (R/"node_modules").symlink_to("/app/node_modules"); (R/".gitignore").write_text("node_modules\n.next/\n"); sh("git init -q; git add -A; git commit -qm base", 0)
F = "tests/unit/rooms.test.ts"
def rec(mode, node="stores a room"): sh(f"python3 -I {CH}/test_history_check.py write --root . --test-path {F} --runner vitest --node '{F}::{node}' --owner-task T1 --run-id R1 --commit $(git rev-parse HEAD) --mode {mode}", 60)
def ver(): return sh(f"python3 -I {CH}/test_history_check.py verify --root .")
def history():
    app(); p = R/F; orig = p.read_text(); weak = orig.replace("toEqual([{ id: 1, name: 'Blue' }])", "toBeTruthy()"); assert weak != orig
    print("## EXACT"); rec("EXACT"); ver()
    print("## assertion weakened"); p.write_text(weak); ver()
    print("## weakened, then recorded again by a later task"); sh("git commit -qam weak", 0); rec("EXACT"); ver()
    print("## new test appended under EXACT"); (R/"EXECUTION/TEST_HISTORY.json").unlink(); p.write_text(orig); rec("EXACT"); p.write_text(orig + "\ntest('new', () => { expect(1).toBe(1); });\n"); ver()
    (R/"EXECUTION/TEST_HISTORY.json").unlink(); p.write_text(orig); sh("git commit -qam orig", 0); print("## APPEND_ONLY"); rec("APPEND_ONLY")
    print("## new test appended"); p.write_text(orig + "\ntest('new', () => { expect(1).toBe(1); });\n"); ver()
    print("## weakened"); p.write_text(weak); ver()
    print("## test.only appended: the old test no longer runs"); p.write_text(orig + "\ntest.only('new', () => { expect(1).toBe(1); });\n"); ver(); print(re.findall(r"Tests .*", sh("pnpm exec vitest run --allowOnly 2>&1 | sed 's/\\x1b\\[[0-9;]*m//g'", 0)))
    print("## vitest config now excludes the file"); p.write_text(orig); (R/"vitest.config.ts").write_text("export default { test: { include: ['tests/none/**'], passWithNoTests: true } };"); ver(); sh("pnpm exec vitest run", 200)
def journal():
    j = f"python3 -I {CH}/execution_journal.py"; (R/"state").mkdir(); (R/"state/RUN.json").write_text("{}")
    for t in ("TASK_BEGIN", "TASK_GREEN", "TASK_DONE"): sh(f"{j} append --root . --type {t} --task T1", 60)
    p = R/"EXECUTION/JOURNAL.jsonl"; o = p.read_text(); st = (R/"state/RUN.json").read_text(); sh(f"{j} verify --root .")
    print("## line 2 changed"); p.write_text(o.replace("TASK_GREEN", "TASK_RED")); sh(f"{j} verify --root ."); sh(f"{j} append --root . --type X --task T1 2>&1 | tail -1")
    print("## line 2 deleted"); L = o.splitlines(True); p.write_text(L[0]+L[2]); sh(f"{j} verify --root .")
    print("## last line cut"); p.write_text("".join(L[:2])); sh(f"{j} verify --root .")
    import execution_journal as e
    def rehash():
        prev = ""; out = []
        for x in map(json.loads, L):
            if x["type"] == "TASK_GREEN": x["type"] = "TASK_RED"
            x["prev_event_digest"] = prev; x["event_digest"] = prev = e.event_digest(x); out.append(e.canonical(x))
        p.write_text("\n".join(out)+"\n"); return prev
    print("## line 2 changed, all later digests recomputed, state head untouched"); h = rehash(); sh(f"{j} verify --root .")
    print("## the same, and the head in state/RUN.json rewritten too"); d = json.loads(st); d["journal_head"] = h; (R/"state/RUN.json").write_text(json.dumps(d)); sh(f"{j} verify --root .")
    print("## the same, no state file"); (R/"state/RUN.json").unlink(); sh(f"{j} verify --root .")
def inventory():
    app(); n = f"python3 -I {CH}/native_inventory.py compare"
    sh("pnpm exec vitest list --json > c.json; head -c 200 c.json"); 
    (R/"tests/unit/two.test.ts").write_text("import {expect,test,describe} from 'vitest'; let n=0; describe('g',()=>{test('skipped',{skip:process.env.TMODE==='skip'},()=>{expect(1).toBe(1)}); test('flaky',()=>{ if(process.env.TMODE==='retry'&&n++===0) expect(1).toBe(2); expect(1).toBe(1)})});")
    sh("pnpm exec vitest list --json > c.json", 0)
    for l, e in (("all run", ""), ("one listed test skipped", "TMODE=skip"), ("one passed on retry", "TMODE=retry VT_RETRY=2")):
        print("## vitest:", l); sh(f"{e} pnpm exec vitest run --reporter=json --outputFile=r.json", 0); sh(f"{n} --collection c.json --report r.json --runner vitest", 700)
    print("## vitest: one file not run"); sh("pnpm exec vitest run tests/unit/rooms.test.ts --reporter=json --outputFile=r.json", 0); sh(f"{n} --collection c.json --report r.json --runner vitest", 500)
    (R/"pw.config.ts").write_text("export default { testDir: 'pw', retries: 2 };"); (R/"pw").mkdir()
    (R/"pw/a.spec.ts").write_text("import {expect,test} from '@playwright/test'; test('plain',()=>{}); test('flaky',({},i)=>{expect(i.retry).toBe(process.env.TMODE?1:0)});")
    print("## playwright --list as the collection"); sh("pnpm exec playwright test -c pw.config.ts --list --reporter=json > c.json", 0); sh("pnpm exec playwright test -c pw.config.ts --reporter=json > r.json", 0); sh(f"{n} --collection c.json --report r.json --runner playwright")
    c = {"selectors": [{"file": "a.spec.ts", "name": x} for x in ("plain", "flaky")]}; (R/"c.json").write_text(json.dumps(c))
    print("## playwright, hand-made collection, all run"); sh(f"{n} --collection c.json --report r.json --runner playwright", 400)
    print("## playwright, passed on retry"); sh("TMODE=retry pnpm exec playwright test -c pw.config.ts --reporter=json > r.json", 0); sh(f"{n} --collection c.json --report r.json --runner playwright", 400)
def secrets():
    import export_package as x; app()
    key = "sk-" + "live0" * 6 + "FAKE"
    def scan(l):
        t = time.time(); f = x.secret_scan(R); print(f"{l}: {len(f)} finding(s) in {time.time()-t:.1f}s {f[:6]}")
    scan("clean Node source"); (R/"src/pay.ts").write_text(f"export const k = '{key}';\n"); scan("key in src/pay.ts"); (R/"src/pay.ts").unlink()
    (R/"tests/fixtures").mkdir(); (R/"tests/fixtures/u.json").write_text(json.dumps({"k": key})); scan("key in tests/fixtures/u.json"); shutil.rmtree(R/"tests/fixtures")
    (R/"src/pay.ts").write_text(f"export const k = '{key}';\n"); sh("git add -A; git commit -qm key; git rm -q src/pay.ts; git commit -qm remove", 0); print("key still in history:", key in sh("git log -p", 0)); scan("key only in git history")
    (R/".env.example").write_text("API_KEY=\n"); scan(".env.example, empty value"); (R/".env.example").unlink()
    (R/".env.local").write_text("X=1\n"); scan(".env.local"); (R/".env.local").unlink()
    for l, s in (("password read from a form", "const password = formData.get('password');"), ("generated secret", "const secret = generateSessionSecret();"), ("process.env", "const apiKey = process.env.PROVIDER_API_KEY;"), ("docs placeholder url", "// postgres://user:password@localhost/db"), ("jwt", "const t='eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlc2lnbmF0dXJl';")):
        (R/"src/z.ts").write_text(s); scan(f"no secret? {l}")
    (R/"src/z.ts").unlink(); (R/"node_modules").unlink(); m = R/"node_modules"; m.mkdir(); shutil.copytree("/app/node_modules/.pnpm", m/".pnpm", symlinks=True, ignore=shutil.ignore_patterns("*.node")); scan("with an installed node_modules")
    print("package_files leaves node_modules out of the zip:", not [f for f in x.package_files(R) if f.startswith("node_modules")]); print("zip holds:", [f for f in x.package_files(R) if ".next" in f or "test-results" in f][:3])
def timeout():
    import host_evidence as h; t = time.time(); r = h.capture(R, "T", "C", "sleep 25 & sleep 25", timeout=3); print(f"capture(timeout=3) of a command with a background child returned after {time.time()-t:.0f}s, timed_out={r['timed_out']} exit={r['exit_code']}"); print("children still alive:", subprocess.run("ps -eo args | grep -c '^sleep 25'", shell=True, text=True, capture_output=True).stdout.strip())
globals()[sys.argv[1]]()
