"""Drive the real `onepack.py evidence ...` CLI on a real Node project.

The CLI only works inside a complete old-style package, so the package comes from
verify_skill.write_v6_chain_package (the verifier's own fixture) and the Node
project is copied into it. usage: tdd.py <scenario>
"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
SK = Path(os.environ.get("SK", "/base")); CH = SK/"templates/package/checks"
sys.dont_write_bytecode = True
sys.path.insert(0, str(CH))
import verify_skill as v
CLI = str(CH/"onepack.py")
NAME = "stores a room"; T = "tests/t00.spec.ts"; J = "evidence/T00/A-T00-1/junit.xml"
STUB = "export type Room = { id: number; name: string };\nexport const listRooms = (): Room[] => [];\nexport const addRoom = (name: string): Room => ({ id: 0, name });\n"
GOOD = Path("/app/src/rooms.ts").read_text()
UNIT = '''import { expect, test } from 'vitest';
import { GET, POST } from '../app/api/rooms/route';
process.env.ROOMS_FILE = `/tmp/rooms-${process.pid}-${Date.now()}.json`;
const M = process.env.TMODE;
const post = (b: unknown) => POST(new Request('http://x/', { method: 'POST', body: JSON.stringify(b) }));
let n = 0;
test('other test', () => { expect(1).toBe(M === 'red-other' ? 2 : 1); });
%s('%s', { skip: M === 'skip' || M === 'red-other' }, async () => {
  if (M === 'fail') expect('mode').toBe('fail');
  if (M === 'retry' && n++ === 0) expect('first try').toBe('second try');
  const res = await post({ name: 'Blue' });
  expect(res.status).toBe(201);
  expect(await (await GET()).json()).toEqual([{ id: 1, name: 'Blue' }]);
});
''' 
PWT = '''import { expect, test } from '@playwright/test';
const M = process.env.TMODE;
test('other test', () => { expect(1).toBe(1); });
test('%s', async ({ page }, info) => {
  test.skip(M === 'skip');
  if (M === 'fail') await expect(page.locator('#never')).toBeVisible({ timeout: 500 });
  if (M === 'retry' && info.retry === 0) expect('first try').toBe('second try');
  await page.goto('/');
  await page.getByRole('button', { name: 'Add room' }).click();
  await page.getByLabel('Name').fill('Blue');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('listitem')).toHaveText(['Blue'], { timeout: 3000 });
});
''' % NAME

def build(cmd, test, fileattr=True, pw=False):
    root = Path(tempfile.mkdtemp(prefix="nodepkg-", dir="/work"))/"pkg"; root.mkdir()
    v.write_v6_chain_package(root, gate_command=cmd)
    for p in ("app", "package.json", "tsconfig.json"):
        s = Path("/app")/p; (shutil.copytree if s.is_dir() else shutil.copy)(s, root/p)
    (root/"node_modules").symlink_to("/app/node_modules")
    v.write(root/".gitignore", "node_modules\n.next/\ntest-results/\ndata/\nnext-env.d.ts\n__pycache__/\n")
    v.write(root/"app/api/rooms/route.ts", (root/"app/api/rooms/route.ts").read_text().replace("../../../src/rooms", "../../../src/t00/rooms"))
    v.write(root/"vitest.config.ts", "import { defineConfig } from 'vitest/config';\nexport default defineConfig({ test: { include: ['tests/t00.spec.ts'], cache: false, retry: Number(process.env.VT_RETRY ?? 0)%s } });\n"
            % (", reporters: [['default'], ['junit', { outputFile: '%s', addFileAttribute: true }]]" % J if fileattr else ""))
    port = 4000 + os.getpid() % 2000
    v.write(root/"playwright.config.ts", f"import {{ defineConfig }} from '@playwright/test';\nexport default defineConfig({{ testDir: 'tests', retries: Number(process.env.PW_RETRIES ?? 0), reporter: [['list'], ['junit', {{ outputFile: '{J}' }}]], use: {{ baseURL: 'http://127.0.0.1:{port}' }}, webServer: {{ command: 'pnpm exec next dev -p {port}', url: 'http://127.0.0.1:{port}' }} }});\n")
    v.write(root/"src/t00/rooms.ts", STUB)
    codes = [v.run([str(CH/"build_onepack.py"), "--root", str(root), "--write"])[0],
             v.run([str(CH/"gspec.py"), "write", "--root", str(root)])[0], v.refresh_team_audit(root)]
    v.prepare_run_package(root); v.write_cognition_receipt(root, "START_00")
    c, o = v.run([CLI, "run", "task-begin", "--task", "T00", "--root", str(root), "--write"]); codes.append(c)
    if any(codes): print("PACKAGE SETUP", codes, o[-600:]); sys.exit(9)
    v.write(root/T, test)
    return root

def cli(root, *a, **env):
    p = subprocess.run([sys.executable, "-I", CLI, *a, "--root", str(root), "--write"], text=True, capture_output=True, env=dict(os.environ, **env))
    try: d = json.loads(p.stdout)
    except Exception: d = {"raw": (p.stdout+p.stderr)[-500:]}
    return p.returncode, d

def tdd(root, phase, cmd, **env):
    c, d = cli(root, "evidence", "tdd", "--task", "T00", "--case", "A-T00-1", "--phase", phase, "--command", cmd, "--test-file", T,
               "--test-node", f"{T}::{env.pop('NODE', NAME)}", "--junit", J, "--assertion", "POST then GET returns the room", **env)
    print(f"{phase:9}{env or ''} exit {c}: {d.get('result')} {str(d.get('error') or '')[:260]} {d.get('failure_type') or ''} {str(d.get('failure_message') or '')[:140]} {d.get('raw','')}"); return d

def suite(root, phase, cmd, **env):
    c, d = cli(root, "evidence", "tdd-suite", "--task", "T00", "--phase", phase, "--command", cmd, "--test-file", T, "--junit", J,
               "--case-node", f"A-T00-1={T}::{NAME}", "--case-assertion", "A-T00-1=POST then GET returns the room", **env)
    print(f"suite {phase:6}{env or ''} exit {c}: {d.get('result')} {str(d.get('error') or '')[:260]} {json.dumps(d.get('cases'))[:300]} {d.get('raw','')}")

def freeze(root):
    c, d = cli(root, "run", "task-freeze", "--task", "T00"); print("freeze   exit", c, str(d.get("error") or "")[:200])
    return json.loads((root/"state/TASK_RUNS/T00.json").read_text())["candidate"]["digest"] if c == 0 else ""

def formal(root, cand, cmd, **env):
    c, d = cli(root, "evidence", "run", "--task", "T00", "--case", "A-T00-1", "--command", cmd, "--artifact", J, "--candidate", cand, **env)
    acc = json.loads((root/"EXECUTION/ACCEPTANCE.json").read_text()); g = next(x for x in acc["gates"] if (x.get("gate_id") or x.get("acceptance_id")) == "A-T00-1")
    jx = (root/J).read_text() if (root/J).exists() else ""
    import re
    print(f"evidence run {env} exit {c}: result={d.get('result')} error={d.get('error')} runner_exit={d.get('exit_code')} validation={d.get('validation_errors')} blockers={str(d.get('gate_blockers'))[:200]} gate_status={g.get('status')} hist={d.get('test_history_record') or d.get('test_history_error')}\n    junit: {re.findall(r'<testsuites[^>]*>', jx)[:1]} skipped_tags={jx.count('<skipped')} failure_tags={jx.count('<failure')} words={sorted(set(re.findall(r'(?i)flaky|retry[^ ]*', jx)))}\n    recorded fields mentioning tests: {[k for k in d if 'test' in k or 'skip' in k or 'retr' in k]}")

VT = f"pnpm exec vitest run {T}"; TRICK = f"{VT} # {T}::{NAME}"; REP = f"{VT} --reporter=junit --outputFile={J}"
PW = f"pnpm exec playwright test {T} # {T}::{NAME}"
def unit(fn="test"): return UNIT % (fn, NAME)
def good(root): v.write(root/"src/t00/rooms.ts", GOOD)
def green(root, cmd): good(root); c = freeze(root); tdd(root, "green", cmd); return c

def natural(): r = build(REP, unit(), False); tdd(r, "red", REP)
def documented():
    cmd = f"pnpm exec vitest run '{T}::{NAME}' --reporter=junit --outputFile={J}"; r = build(cmd, unit(), False); tdd(r, "red", cmd)
def default_junit(): cmd = f"{REP} # {T}::{NAME}"; r = build(cmd, unit(), False); tdd(r, "red", cmd)
def cycle():
    r = build(TRICK, unit()); tdd(r, "red", TRICK); green(r, TRICK)
    v.write(r/"src/t00/rooms.ts", GOOD + "\n// refactored\n"); tdd(r, "refactor", TRICK)
def suite_natural(): r = build(VT, unit()); suite(r, "red", VT); good(r); freeze(r); suite(r, "green", VT)
def suite_default_junit(): r = build(REP, unit(), False); suite(r, "red", REP)
def in_describe():
    t = unit().replace(f"test('{NAME}'", f"describe('rooms', () => {{ test('{NAME}'").replace("import { expect,", "import { describe, expect,") + "});\n"
    r = build(TRICK, t); tdd(r, "red", TRICK)
    n = f"rooms > {NAME}"; c2 = f"{VT} # {T}::{n}"; r = build(c2, t); tdd(r, "red", c2, NODE=n)
def red_wrong():
    for label, imp, body in (("syntax error in test", "", "const = ;\n"), ("missing local module, static import", "import '../src/t00/nope';\n", ""),
                             ("missing npm package, static import", "import 'not-installed-pkg';\n", "")):
        r = build(TRICK, imp + unit() + body); print("--", label); tdd(r, "red", TRICK)
def red_wrong2():
    for label, stmt in (("missing local module, imported inside the test", "await import('../src/t00/nope' + '');"), ("missing npm package inside the test", "await import('not-installed-pkg' + '');"),
                        ("TypeError inside the test", "(undefined as any).x();"), ("TypeError naming an assert function", "(undefined as any).assertRoom();")):
        r = build(TRICK, unit().replace("  const res =", f"  {stmt}\n  const res =")); print("--", label); tdd(r, "red", TRICK)
def red_wrong3():
    r = build(TRICK, unit().replace(NAME, "renamed")); print("-- node not in the test file"); tdd(r, "red", TRICK)
    c = f"{VT} -t nomatch # {T}::{NAME}"; r = build(c, unit()); print("-- filter matches no test"); tdd(r, "red", c)
    c = f"pnpm exec vitest run tests/none.spec.ts # {T}::{NAME}"; r = build(c, unit()); print("-- file filter matches no file"); tdd(r, "red", c)
    r = build(TRICK, unit()); v.write(r/"src/t00/rooms.ts", GOOD); v.write(r/T, unit()); print("-- source written before RED"); tdd(r, "red", TRICK)
def never_ran():
    r = build(TRICK, unit()); print("-- RED: target skipped, another test fails"); tdd(r, "red", TRICK, TMODE="red-other")
    tdd(r, "red", TRICK); good(r); c = freeze(r); print("-- GREEN: target skipped, another test passes"); tdd(r, "green", TRICK, TMODE="skip"); tdd(r, "green", TRICK)
    print("-- formal evidence run, target skipped"); formal(r, c, TRICK, TMODE="skip")
def retry():
    r = build(TRICK, unit()); tdd(r, "red", TRICK); good(r); c = freeze(r); print("-- fails on every try"); tdd(r, "green", TRICK, TMODE="fail")
    print("-- first try fails, no retry allowed"); tdd(r, "green", TRICK, TMODE="retry"); print("-- passes only on retry"); tdd(r, "green", TRICK, TMODE="retry", VT_RETRY="2"); formal(r, c, TRICK, TMODE="retry", VT_RETRY="2")
def verdict(r, label):
    c, o = v.run([CLI, "verify", "--root", str(r)]); d = json.loads(o); print(f"onepack verify after {label}: {d['result']}", sorted({f"{f['severity']}:{f['code']}" for f in d["findings"] if "EVID" in f["code"] or "GATE" in f["code"] or "ACCEPT" in f["code"]})[:12])
def fail_after_pass():
    r = build(TRICK, unit()); good(r); c = freeze(r); formal(r, c, TRICK); verdict(r, "PASS"); formal(r, c, TRICK, TMODE="fail"); verdict(r, "PASS then FAIL")
THROW = STUB.replace("({ id: 0, name })", "{ throw new Error('no'); }")
def pw_red():
    global STUB; STUB = THROW
    r = build(PW, PWT); tdd(r, "red", PW)
    import host_evidence as h
    for row in h.junit_results(r/J): print("junit row:", {k: row[k][:110] for k in row}, "| node_matches:", h.node_matches(f"{T}::{NAME}", row))
def pw_npx():
    global STUB; STUB = THROW; c = PW.replace("pnpm exec", "npx"); r = build(c, PWT); print("-- npx instead of pnpm exec"); tdd(r, "red", c)
def pw_formal():
    r = build(PW, PWT); good(r); c = freeze(r)
    for e in ({"TMODE": "fail"}, {"TMODE": "pass"}, {"TMODE": "skip"}, {"TMODE": "retry", "PW_RETRIES": "2"}): formal(r, c, PW, **e)
def verify_skip():
    r = build(TRICK, unit()); good(r); c = freeze(r)
    for label, env in (("all passed", {}), ("target skipped", {"TMODE": "skip"}), ("passed on retry", {"TMODE": "retry", "VT_RETRY": "2"})):
        formal(r, c, TRICK, **env); verdict(r, label)
    _, o = v.run([CLI, "verify", "--root", str(r)])
    for f in json.loads(o)["findings"]:
        if f["severity"] in ("P0", "P1"): print("  ", f["code"], str(f.get("message") or f)[:220], f.get("path"))
def export():
    root = Path(tempfile.mkdtemp(prefix="exp-", dir="/work"))/"pkg"; root.mkdir(); v.write_v6_chain_package(root)
    print([v.run([str(CH/"build_onepack.py"), "--root", str(root), "--write"])[0], v.run([str(CH/"gspec.py"), "write", "--root", str(root)])[0], v.refresh_team_audit(root)]); v.prepare_run_package(root)
    key = "sk-" + "live0" * 6 + "FAKE"
    def ex(label):
        v.run([str(CH/"build_manifest.py"), "--root", str(root)]); z = root.parent/"o.zip"; z.unlink(missing_ok=True)
        c, o = v.run([str(CH/"export_package.py"), "--root", str(root), "--out", str(z), "--allow-warn"]); d = json.loads(o)
        import zipfile
        names = zipfile.ZipFile(z).namelist() if z.exists() else []
        print(f"{label}: exit {c} {d.get('result')} {str(d.get('errors'))[:300]} files={len(names)} build_output_in_zip={sum(n.startswith(('.next/','test-results/')) for n in names)} key_in_zip={any(key.encode() in zipfile.ZipFile(z).read(n) for n in names)}")
    ex("clean package"); f = root/"src/pay.ts"; v.write(f, f"export const k = '{key}';\n"); ex("key in src/pay.ts"); f.unlink()
    g = root/"tests/fixtures/u.json"; v.write(g, json.dumps({"k": key})); ex("key in tests/fixtures"); 
    subprocess.run("git add -A; git commit -qm k; git rm -qrf tests/fixtures; git commit -qm rm", shell=True, cwd=root); ex("key only in git history")
    v.write(root/".next/server/app/page.js", "x"); v.write(root/"test-results/t/error-context.md", "x"); ex("with .next and test-results")
    shutil.rmtree(root/".next"); shutil.rmtree(root/"test-results"); v.write(root/"package.json", '{"name":"x","dependencies":{"is-number":"7.0.0"}}'); subprocess.run("pnpm install --silent", shell=True, cwd=root); ex("after pnpm install of one small package")
def isolated():
    import host_evidence as h
    r = Path(tempfile.mkdtemp(dir="/work"))
    v.write(r/"t.py", "import sys; sys.path.insert(0, '.')\nfrom impl import f\nassert f() == 1\n")
    for flag in ("", "-I "):
        out = []
        for x in (0, 1):
            v.write(r/"impl.py", f"def f():\n    return {x}\n"); os.utime(r/"impl.py", (1700000000,)*2); out.append(h.capture(r, "T", "C", f"python3 {flag}t.py")["exit_code"])
        print(f"python3 {flag}t.py: wrong code exit {out[0]} (want 1), right code exit {out[1]} (want 0)"); shutil.rmtree(r/"__pycache__", ignore_errors=True)
def history():
    r = build(TRICK, unit()); good(r); c = freeze(r); formal(r, c, TRICK)
S = [natural, documented, default_junit, cycle, suite_natural, suite_default_junit, in_describe, red_wrong, red_wrong2, red_wrong3, never_ran, retry, fail_after_pass, pw_red, pw_npx, pw_formal, verify_skip, export, isolated]
if len(sys.argv) > 1: {f.__name__: f for f in S}[sys.argv[1]]()
else: print(" ".join(f.__name__ for f in S))
