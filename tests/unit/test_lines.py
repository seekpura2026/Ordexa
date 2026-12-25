"""排班：谁等谁、谁和谁撞、开几路、派工单写得全不全；第 7 步跟它有关的拦和提醒。"""
import atexit
import copy
import json
import re
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import context  # noqa: F401
import base
import lines
import named
import plan
from big import big, by_module, scheduled
from globs import overlap
from office import office
from support import Case, behavior, card, faced, make_skill, package_files, write

BIG, FILES = big()
SCHEDULED = scheduled(by_module(FILES))


def package(files, sources=None, building=False):
    folder = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    write(Path(folder) / ("package" if building else "."), {"sources/" + k: v for k, v in (sources or {"PRD.md": "库存不能是负数\n"}).items()})
    write(Path(folder) / "package", files if building else faced(files))
    if building:
        write(folder, {"package/MANIFEST.json": {"files": {}}, "START.md": "开始"})
    return plan.Package(base.Project(folder))


def units(*rows, handoffs=(), lines=None, tables=None, starts=None, **more):
    """一份只有后台的包。rows：(块, 几条行为, [等哪几块], {files, writes, calls})，一块一张卡；第一行是样板块。starts：块 → 第几个 START。"""
    files = package_files()
    files["acceptance.json"] = [behavior("B-001"), behavior("B-002", journey="J-01")]
    del files["tasks/T-02.md"]
    files["tasks/T-01.md"] = card("T-01", "B-001, B-002")
    files["plan.json"] = {"starts": [files["plan.json"]["starts"][0]], "handoffs": list(handoffs)}
    if lines:
        files["plan.json"]["lines"] = lines
    ops, held = {}, {}
    for number, (unit, count, waits, extra) in enumerate(rows, 1):
        n = unit[2:]
        ids = [f"B-{n}{k:02}" for k in range(1, count + 1)]
        writes = extra.get("writes", [f"own_{n}"])
        ops[f"/api/{n}"] = {"post": {"operationId": f"do{n}", "x-requirements": ["R-001"], "x-caller": "worker", "x-tables": {"read": extra.get("reads", []), "write": writes}, "responses": {"200": {}, "409": {}}}}
        files["acceptance.json"] += [behavior(i, covers=[f"do{n}:200", f"do{n}:409"]) for i in ids]
        calls = [f"do{n}", *extra.get("calls", [])]
        held.update(dict.fromkeys([*writes, *extra.get("reads", [])]))
        files[f"tasks/T-{n}.md"] = card(f"T-{n}", ", ".join(ids), ", ".join(["T-01", *(f"T-{w[2:]}" for w in waits)]), operations=", ".join(calls), tables=", ".join(dict.fromkeys([*writes, *extra.get("reads", [])])),
                                        files=extra.get("files", f"src/m{n}/**, tests/m{n}/**"))
        at = (starts or {}).get(unit, 1)
        while len(files["plan.json"]["starts"]) <= at:
            files["plan.json"]["starts"].append({"id": f"S-{len(files['plan.json']['starts'])}", "title": "业务", "goal": "走通", "units": []})
        files["plan.json"]["starts"][at]["units"].append({"id": unit, "title": f"业务{n}", "journeys": [], "tasks": [f"T-{n}"]})
    files["design/api.json"] = {"openapi": "3.1.0", "paths": ops}
    files["design/data.sql"] = "\n".join(f"{(tables or {}).get(t, '')}create table {t} (id text);" for t in held)
    return {**files, **more}


def row(unit, count=5, waits=(), **extra):
    return unit, count, list(waits), extra


def chain(length=12, data=()):
    """一条直线：每块都等前一块。data 里的那几块改成只用样例。"""
    rows, handoffs = [row("U-02")], []
    for n in range(3, 3 + length):
        borrowed = n in data
        rows.append(row(f"U-{n:02}", 5, [] if borrowed or n == 3 else [f"U-{n - 1:02}"], reads=[f"own_{n - 1:02}"] if n > 3 else []))
        if n > 3:
            handoffs.append({"id": f"H-{n:02}", "kind": "data" if borrowed else "code", "from": f"T-{n - 1:02}", "to": f"T-{n:02}", "what": f"第 {n - 1} 块的结果", "behaviors": [f"B-{n:02}01"]})
    return units(*rows, handoffs=handoffs)


class Globs(unittest.TestCase):
    def test_overlap(self):
        for a, b, wanted in (
                ("src/orders/**", "src/orders/list.ts", "yes"), ("src/{a,b}.ts", "src/c.ts", ""), ("src/{a,b}.ts", "src/b.ts", "yes"), ("src/*.ts", "src/a/b.ts", ""), ("src/**/*.ts", "src/a.ts", "yes"),
                ("src/**/*.ts", "src/a/b.css", ""), ("src/a*.ts", "src/*b.ts", "yes"), ("src/a*.ts", "src/b*.ts", ""), ("app/requests/[id]/**", "app/requests/[id]/page.tsx", "yes"), ("app/requests/[id]/**", "app/requests/i/page.tsx", ""),
                ("**", "a/b/c", "yes"), ("**/*.test.ts", "tests/a.test.ts", "yes"), ("src/orders/", "src/orders/a.ts", "yes"), ("src/orders", "src/orders/a.ts", "maybe"), ("src/orders", "src/orders-old/a.ts", ""),
                ("./src/a.ts", "src/a.ts", "yes"), ("src/a?.ts", "src/ab.ts", "yes"), ("src/a?.ts", "src/a.ts", ""), ("src/{a,b}/{c,d}.ts", "src/b/{d,e}.ts", "yes"), ("Dockerfile", "deploy/Dockerfile", "")):
            self.assertEqual((overlap(a, b), overlap(b, a)), (wanted, wanted), (a, b))


class Schedule(unittest.TestCase):
    def test_a_straight_line_is_not_split(self):
        got = lines.of(package(chain()))
        self.assertEqual((got.count, set(got.times.values())), (1, {got.times[1]}))
        self.assertEqual(got.why, "开几路都一样快，不开")
        text = got.page()
        self.assertIn("不开路，照 `next` 一张一张做", text)
        for n in range(4, 15):
            self.assertIn(f"- U-{n:02} 等 U-{n - 1:02}（T-{n:02} 依赖 T-{n - 1:02}", text)
        self.assertEqual(got.names(), ["LINES.md"], "不开路就没有派工单")

    def test_turning_some_into_data_opens_lines(self):
        before, after = lines.of(package(chain())), lines.of(package(chain(data=(7, 11))))
        self.assertEqual(before.count, 1)
        self.assertEqual(after.count, 3)
        self.assertEqual((before.times[1], after.times[1], after.times[3]), (67, 67, 27))
        self.assertEqual((after.waits("U-07"), after.borrows("U-07")), (set(), {"U-06"}))
        self.assertEqual((after.waits("U-08"), after.borrows("U-08")), ({"U-07"}, set()))

    def test_few_cards_and_a_written_number(self):
        few = [row(f"U-{n:02}") for n in range(2, 11)]
        self.assertEqual(lines.of(package(units(*few))).count, 1)
        self.assertIn("不超过 10 张，不开路", lines.of(package(units(*few))).why)
        more = lines.of(package(units(*few, row("U-11"))))
        self.assertGreater(more.count, 1)
        said = lines.of(package(units(*few, lines=2)))
        self.assertEqual((said.count, said.why), (2, "plan.json 的 lines 写了 2"))

    def test_who_clashes_with_whom(self):
        files = units(row("U-02"), row("U-03", files="src/orders/**, tests/a/**"), row("U-04", files="src/orders/list.ts, tests/b/**"), row("U-05", writes=["stock"]), row("U-06", writes=["stock"]),
                      row("U-07", writes=["log"]), row("U-08", writes=["log"]), row("U-09", waits=["U-03"]), row("U-10", waits=["U-09"]), row("U-11", files="src/orders"),
                      tables={"log": "-- append: 每个写操作\n"})
        got = lines.of(package(files))
        self.assertEqual(got.clash("U-03", "U-04"), "都要动 `src/orders/**` 和 `src/orders/list.ts`")
        self.assertEqual(got.clash("U-06", "U-05"), "都写表 stock")
        self.assertEqual(got.clash("U-07", "U-08"), "", "谁都往里加的表不算撞")
        self.assertEqual(got.clash("U-03", "U-05"), "")
        self.assertEqual((got.clash("U-10", "U-03"), got.clash("U-03", "U-10")), ("U-10 要等 U-03 的代码",) * 2)
        self.assertIn("说不准是不是同一处，当撞", got.clash("U-04", "U-11"))
        self.assertIn("样板块", got.clash("U-02", "U-05"))
        self.assertIn("S-0", got.clash("U-01", "U-05"))
        self.assertEqual(got.files("U-03"), {"src/orders/**", "tests/a/**"})
        plain = lines.of(package({**files, "design/data.sql": files["design/data.sql"].replace("-- append: 每个写操作\n", "")}))
        self.assertEqual(plain.clash("U-07", "U-08"), "都写表 log")

    def test_one_table_through_a_third_block(self):
        """两块都写库存，可改数只调第三块交来的函数：不撞。"""
        def told(third=("stock",), kinds=("code", "code"), sides=("T-05", "T-06"), giver="T-03", held=()):
            files = units(row("U-02", writes=["own_02", *(third if giver == "T-02" else ())]), row("U-03", writes=["own_03", *(third if giver == "T-03" else ())], reads=list(held)), row("U-05", writes=["stock"], waits=["U-03"]), row("U-06", writes=["stock"], waits=["U-03"]),
                          row("U-07", writes=["stock"]), handoffs=[{"id": f"H-{n:02}", "kind": kind, "from": giver, "to": to, "what": "adjustStock(tx, id, delta)", "behaviors": [f"B-{to[2:]}01"]} for n, (kind, to) in enumerate(zip(kinds, sides), 1)])
            for h in files["plan.json"]["handoffs"]:
                if h["kind"] == "none":
                    del h["kind"]
            return lines.of(package(files))
        self.assertEqual(told().clash("U-05", "U-06"), "")
        self.assertEqual(told(kinds=("none", "code")).clash("U-06", "U-05"), "", "不写 kind 就是 code")
        self.assertEqual(told(giver="T-02").clash("U-05", "U-06"), "", "第三块可以就是样板块")
        self.assertEqual(told().startable({"U-01", "U-02", "U-03"}, ["U-05"])[1].get("U-06"), "最多同时 1 路，满了", "不是因为撞")
        for wrong in (told(sides=("T-05",), kinds=("code",)), told(third=()), told(kinds=("code", "data"))):
            self.assertEqual(wrong.clash("U-05", "U-06"), "都写表 stock")
        self.assertEqual(told().clash("U-05", "U-07"), "都写表 stock", "没有交接的那块照旧撞")
        self.assertEqual(told(third=(), held=("stock",)).clash("U-05", "U-06"), "", "第三块只交出一个写表的函数、没有接口写它：卡的 tables 里有就算归它")
        self.assertEqual(told(third=(), held=("stock",), kinds=("code", "data")).clash("U-05", "U-06"), "都写表 stock", "交接不全的还是撞")

    def test_how_many_looks_past_a_plateau(self):
        got = lines.of(package(units(row("U-02"), *(row(f"U-{n}") for n in range(30, 42)))))
        for times, count in (((146, 86, 62, 50, 50, 38), 6), ((100, 50, 50, 50, 50, 50), 2), ((100, 95, 60, 58, 57, 56), 3), ((100, 85, 84, 84, 84, 84), 1), ((100,) * 6, 1), ((152, 87, 67, 57, 50, 47), 5)):
            got.times = dict(enumerate(times, 1))
            self.assertEqual(got._pick()[0], count, times)
        self.assertEqual(got._pick()[1], "5 路比一张一张做省 67% 的时间，再往上，平均每多开一路省不出一成")

    def test_what_can_start(self):
        files = units(row("U-02"), row("U-03"), row("U-04", waits=["U-03"]), row("U-05", files="src/x/**"), row("U-06", files="src/x/a.ts"), row("U-07", 9), row("U-08"), starts={"U-08": 2}, lines=3)
        got = lines.of(package(files))
        self.assertEqual(got.startable([], [])[0], ["U-01"])
        self.assertEqual(got.startable([], ["U-01"])[0], [])
        good, held = got.startable({"U-01"}, [])
        self.assertEqual((good, held["U-05"]), (["U-02"], "先单独做完样板块 U-02"))
        good, held = got.startable({"U-01", "U-02"}, [])
        self.assertEqual(good, ["U-03", "U-07", "U-05"], "后面拖着最长一串的先开，同样长照计划的先后")
        self.assertEqual(held["U-04"], "等 U-03 的代码合进来")
        self.assertIn("和先开的 U-05 都要动", held["U-06"])
        self.assertEqual(held["U-08"], "最多同时 3 路，还没开满，这次先开 U-03、U-07、U-05，它排在后面")
        good, held = got.startable({"U-01", "U-02", "U-03"}, ["U-05", "U-07"])
        self.assertEqual(good, ["U-04"])
        self.assertIn("和开着的 U-05 都要动", held["U-06"])
        self.assertEqual(got.startable({"U-01", "U-02", "U-03", "U-04", "U-05", "U-07"}, ["U-06"])[0], ["U-08"], "这个 START 没有能开的，就开下一个 START 的")
        self.assertEqual(got.startable(got.units, []), ([], {}))

    def test_the_trial_keeps_its_own_rules(self):
        for files, sources in ((SCHEDULED, BIG), (units(*(row(f"U-{n:02}", n, files="src/same.ts" if n % 3 == 0 else f"src/{n}/**") for n in range(2, 16))), None)):
            got = lines.of(package(files, sources))
            for limit in range(1, 7):
                rows, done = got._run(limit)[1], {}
                self.assertEqual(sorted(u for _, _, u in rows), sorted(got.units), "每块做一次")
                for start, end, u in rows:
                    done[u] = (start, end)
                for u, (start, end) in done.items():
                    beside = [o for o, (x, y) in done.items() if o != u and x < end and start < y]
                    self.assertFalse([o for o in beside if got.clash(u, o)])
                    self.assertFalse([d for d in got.waits(u) if done[d][1] > start])
                    self.assertLessEqual(len([o for o, (x, y) in done.items() if x <= start < y]), limit)

    def test_a_module_package(self):
        begin = time.process_time()
        pack = package(SCHEDULED, BIG)
        self.assertEqual([p.what for p in pack.check(8)], [])
        got = lines.of(pack)
        self.assertGreater(got.count, 1)
        self.assertEqual((got.waits("U-01005"), got.borrows("U-01008"), got.waits("U-01008"), got.waits("U-03004")), ({"U-01002"}, {"U-02006"}, set(), {"U-02009"}))
        self.assertIn("src/menu/**", got.clash("U-01008", "U-03007"))
        self.assertEqual(got.clash("U-02009", "U-02012"), "都写表 form_008")
        self.assertEqual(got.clash("U-02012", "U-03010"), "")
        sources, files = big(things=75, more=16, padding=640)
        large = package(by_module(files), sources)
        large.tasks(), large.operations(), large.tables()
        begin = time.process_time()
        got = lines.of(large)
        got.pages()
        took = time.process_time() - begin
        print(json.dumps({"块": len(got.units), "开几路": got.count, "试算": got.times, "排班秒": round(took, 2)}, ensure_ascii=False))
        self.assertLess(took, 2)


class Rules(unittest.TestCase):
    """第 7 步：写错的拦，说不准的提醒。"""

    def look(self, files, **more):
        pack = package(files, **more)
        return [(p.name, p.what, p.where) for p in pack.check(7)], pack.project.notes

    def one(self, files, name, what, where="package/plan.json"):
        bad, _ = self.look(files)
        self.assertEqual(len(bad), 1, bad)
        self.assertEqual(bad[0][0], name)
        self.assertIn(what, bad[0][1])
        self.assertIn(where, bad[0][2])

    def data(self, second=None, **more):
        rows = [row("U-02"), row("U-03"), second or row("U-04", reads=["own_03"])]
        return units(*rows, handoffs=[{"id": "H-01", "kind": "data", "from": "T-03", "to": "T-04", "what": "数", "behaviors": ["B-0401"]}], **more)

    def test_data_as_it_should_be(self):
        self.assertEqual(self.look(self.data())[0], [])

    def test_data_but_joined_by_depends(self):
        self.one(self.data(row("U-04", waits=["U-03"])), "断链", "H-01 写成 data，可 U-03 和 U-04 之间有依赖：T-04 依赖 T-03")
        files = units(row("U-02"), row("U-03"), row("U-05", waits=["U-03"]), row("U-04", waits=["U-05"]), handoffs=[{"id": "H-01", "kind": "data", "from": "T-03", "to": "T-04", "what": "数", "behaviors": ["B-0401"]}])
        self.one(files, "断链", "U-04 隔着别的块等 U-03")

    def test_data_but_calls_the_other_side(self):
        self.one(self.data(row("U-04", calls=["do03"])), "断链", "U-04 要调 U-03 做的接口：T-04 用 do03")

    def test_from_a_later_start(self):
        self.one(self.data(starts={"U-03": 2}), "断链", "T-03 在 S-2，比 T-04 的 S-1 还晚")

    def test_the_sample_waits_for_nobody(self):
        files = units(row("U-02", reads=["own_03"]), row("U-03"), handoffs=[{"id": "H-01", "kind": "data", "from": "T-03", "to": "T-02", "what": "数", "behaviors": ["B-0201"]}])
        self.one(files, "断链", "样板块 U-02 要等后面的 U-03 给数据")

    def test_code_still_needs_depends(self):
        files = self.data()
        files["plan.json"]["handoffs"][0]["kind"] = "code"
        self.one(files, "断链", "T-04 没有直接或间接依赖 T-03")
        del files["plan.json"]["handoffs"][0]["kind"]
        self.one(files, "断链", "T-04 没有直接或间接依赖 T-03")

    def test_odd_words(self):
        files = self.data()
        files["plan.json"]["handoffs"][0]["kind"] = "both"
        self.assertIn(("格式不对", "H-01 的 kind 写的是 'both'"), [b[:2] for b in self.look(files)[0]])
        for number in (1, 7, True):
            files = self.data()
            files["plan.json"]["lines"] = number
            self.one(files, "格式不对", f"plan.json 的 lines 写的是 {number}")

    def test_everything_is_only_for_the_first_card(self):
        files = units(row("U-02"), row("U-03", files="**"))
        self.one(files, "格式不对", "T-03 的 files 写了 **", "package/tasks/T-03.md")
        bad, notes = self.look(files, building=True)
        self.assertEqual(bad, [], "旧包里已经这么写的，只提醒")
        self.assertTrue(any("只有 S-0 的卡能写 **" in n and "T-03" in n for n in notes))

    def wide(self, *rows, **more):
        """凑够 11 张卡，排班才说话。"""
        return units(row("U-02"), *rows, *(row(f"U-{n}") for n in range(30, 40)), **more)

    def test_the_four_reminders(self):
        files = self.wide(row("U-03", files="src/menu.ts, src/a/**"), row("U-04", files="src/menu.ts, src/b/**"), row("U-05", writes=["stock"]), row("U-06", writes=["stock"]),
                          row("U-07", waits=["U-03"]), row("U-08", waits=["U-05"], reads=["stock"]))
        bad, notes = self.look(files)
        self.assertEqual(bad, [])
        text = "\n".join(notes)
        self.assertRegex(text, r"有 2 对块本来能同时做.*文件 `src/menu.ts`（U-03、U-04）；表 stock（U-05、U-06）")
        self.assertIn("多半只是先后顺序：T-07 依赖 T-03。", text)
        self.assertIn("只看出用了对方写的表：T-08 依赖 T-05（stock）", text)
        self.assertRegex(text, r"排班：18 张卡，最长一串 U-01 → U-02 → .*试算做完要多久（一条行为算一份）：1 路 \d+，2 路 .*6 路 \d+。")
        lost = [n for n in notes if "没写交的是什么" in n]
        self.assertEqual(len(lost), 1)
        self.assertNotIn("T-07", lost[0], "同一条不说两遍")

    def heavy(self, many):
        """样板块多四张卡：T-41 走旅程，T-42 谁也用不到，T-43 改部署脚本，T-44 是 T-43 要的。many：T-41 几条行为。"""
        files = self.wide()
        unit = files["plan.json"]["starts"][1]["units"][0]
        unit["journeys"] = ["J-01"]
        for ident, count, depends, place in (("T-41", many, "T-02", "src/m41/**"), ("T-42", 5, "T-41", "src/m42/**"), ("T-43", 1, "T-44", "scripts/smoke.sh"), ("T-44", 1, "T-01", "src/m44/**")):
            ids = [f"B-{ident[2:]}{k:02}" for k in range(1, count + 1)]
            files["acceptance.json"] += [behavior(i, **({"journey": "J-01"} if i == "B-4101" else {})) for i in ids]
            files[f"tasks/{ident}.md"] = card(ident, ", ".join(ids), depends, files=place)
            unit["tasks"].append(ident)
        return files

    def test_a_sample_block_that_holds_everyone_up(self):
        said = "样板块占了全部行为的 45%（42 条），别的路都在等它。它的旅程用不到的卡：T-42。能挪到后面的块就挪。"
        self.assertIn(said, self.look(self.heavy(30))[1])
        self.assertFalse([n for n in self.look(self.heavy(5))[1] if "样板块占了" in n], "不到三分之一不说")
        files = self.heavy(30)
        files["tasks/T-41.md"] = files["tasks/T-41.md"].replace("depends: T-02", "depends: T-02, T-42")
        files["tasks/T-42.md"] = files["tasks/T-42.md"].replace("depends: T-41", "depends: T-02")
        self.assertIn("样板块占了全部行为的 45%（42 条），别的路都在等它。", self.look(files)[1], "都用得到，就不说挪")

    def test_a_chain_longer_than_half(self):
        pack = package(chain())
        pack.check(7)
        self.assertIn("排班：14 张卡，最长一串 超过一半（14/14）：U-01 → U-02", "\n".join(pack.project.notes))
        self.assertIn("最长的一串：超过一半（14/14）：U-01 →", lines.of(pack).page())
        self.assertNotIn("超过一半", "\n".join(self.look(self.wide())[1]))

    def test_where_to_look_for_the_right_shape(self):
        """出包时说得出模板在哪；S-0 的卡不叫死编号。"""
        for spoil in ([], {"a": 1}):
            pack = package({**package_files(), "modules.json": spoil})
            self.assertIn(str(base.TOOL.parent / "templates/each/modules.json"), pack.check(2)[0].fix)
        files = package_files()
        files["tasks/T-02.md"] = files["tasks/T-02.md"].replace("files: src/**, tests/**", "files: ")
        self.assertIn("S-0 的那张卡搭骨架，写 **", package(files).check(7)[0].fix)

    def test_quiet_when_small(self):
        _, notes = self.look(units(row("U-02"), row("U-03", files="src/menu.ts"), row("U-04", files="src/menu.ts")))
        self.assertFalse([n for n in notes if "排班" in n or "本来能同时做" in n])

    def test_a_written_handoff_is_enough(self):
        files = self.wide(row("U-03"), row("U-07", waits=["U-03"]), handoffs=[{"id": "H-01", "from": "T-03", "to": "T-07", "what": "函数", "behaviors": ["B-0701"]}])
        self.assertFalse([n for n in self.look(files)[1] if "跨块" in n or "跨了块" in n])

    def test_broken_plans_do_not_crash(self):
        for spoil in (lambda f: f["plan.json"].update(starts=[]), lambda f: f["plan.json"].update(lines="4"), lambda f: f.update({"tasks/T-03.md": f["tasks/T-03.md"].replace("depends: T-01", "depends: T-07")}),
                      lambda f: f.pop("tasks/T-03.md"), lambda f: f["plan.json"]["starts"][1]["units"][1]["tasks"].append("T-99"), lambda f: f["plan.json"]["handoffs"].append({"id": "H-09", "kind": "data", "from": "T-98", "to": "T-99", "what": "x", "behaviors": ["B-9"]})):
            files = self.wide(row("U-03"), row("U-07", waits=["U-03"]))
            spoil(files)
            pack = package(files)
            self.assertTrue(pack.check(8))
            lines.of(pack).pages()
            named.packed(pack)

    def test_append_tables_need_no_handoff(self):
        files = copy.deepcopy(SCHEDULED)
        files["plan.json"]["handoffs"] = [h for h in files["plan.json"]["handoffs"] if h["id"] != "H-04"]  # 02 和 03 之间就没有交接了
        self.assertEqual(self.look(files, sources=BIG)[0], [])
        files["modules.json"][1]["tables"].append("form_log")
        files["design/data/02.sql"] += "\n" + files["design/data/00.sql"]
        files["design/data/00.sql"] = "-- 没有\n"
        self.assertEqual(self.look(files, sources=BIG)[0], [], "谁都往里加的表，别的模块写它不用交接")
        files["design/data/02.sql"] = files["design/data/02.sql"].replace("-- append: 每个写操作\n", "")
        self.assertIn("写了 02 库存 的表 form_log", self.look(files, sources=BIG)[0][0][1])


class Sheets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = package(SCHEDULED, BIG)
        cls.lines = lines.of(cls.pack)
        sources, files = office()
        cls.office = lines.of(package(files, sources))

    def test_shared_things_it_must_use(self):
        """architecture.md 的“共用的”那张表：这一块要用的几行原样印出来。"""
        head = "| 什么 | 签名和文件 | 哪张卡做 | 哪几块用 | 最容易弄错 |\n|---|---|---|---|---|\n"
        mine, others, every = "| 占用库存 | `lib/reserve.ts`：`reserve(tx \\| db)` | T-02 | U-03 申领 | 同一个事务 |", "| 弹窗 | `app/dialog.tsx` | T-03 | U-04 | 关掉再打开 |", "| 写日志 | `lib/log.ts` | T-01 | 每一块 | 只加不改 |"
        named = "| 查快递 | `lib/ship.ts` | T-02 | 发货、退回、盘点 | 查不到要说 |"
        files = units(row("U-02"), row("U-03"), row("U-04"), lines=2)
        for title in ("### 共用的", "### 2.1 共用的"):
            files["design/architecture.md"] = f"# 架构\n\n{title}\n先读这张表。\n\n{head}<!-- 例子\n| 例子 | x | T-03 | U-03 | x |\n-->\n{mine}\n{others}\n{every}\n\n## 3. 别的\n"
            files["design/architecture.md"] = files["design/architecture.md"].replace(every, f"{every}\n{named}")
            text = lines.of(package(files)).sheet("U-03")
            self.assertIn(f"{head}{mine}\n{every}\n{named}\n\n", text, "写的是块名、认不出归谁的，照样印")
            self.assertNotIn(others, text)
            self.assertNotIn("| 例子 |", text)
        self.assertIn("该共用的：是什么，在哪个文件，还有谁会用到", text)
        self.assertIn("共用的函数和组件各归哪张卡做，看下面列的", text)
        self.assertNotIn("公共组件", text)
        self.assertNotIn("这几样这一块要用", self.lines.sheet("U-01008"), "没有这张表就不说")

    def test_one_that_borrows(self):
        text = self.lines.sheet("U-01008")
        for wanted in ("`line/U-01008`", "package/roles/implementer.md", "`python3 package/tool/ordexa.py show T-01008`", "- `src/form_007/**`", "- `src/menu/index.ts`", "先用 U-02006 盘点单 的样例", "`package/examples/form_005.json`",
                       "接头测试 B-0100601", "不许拿样例顶", "标着“等 U-02006”", "N-01 常用清单的真实样例", "- `package/spec/01.md` 全文（T-01008）", "- T-01008：改盘点单的数（T-02006）", "red T-01008 B-0100601 B-0100602", "green T-01008 B-0100602 B-0100603", "git status --short", "动了单子以外的文件"):
            self.assertIn(wanted, text)
        self.assertNotIn("一次最多 26 件", text, "卡里别的节不抄")
        beside = text.split("可能和你同时在做的块")[1].split("## 接谁的")[0]
        self.assertIn("- U-02006 盘点单：", beside)
        self.assertNotIn("U-03007", beside, "撞着的不会同时开")

    def test_the_other_ends(self):
        self.assertIn("**交给 U-01008 常用清单**（H-03", self.lines.sheet("U-02006"))
        self.assertIn("它现在拿样例顶着", self.lines.sheet("U-02006"))
        self.assertIn("**用 U-01002 申请单 做的**（H-02", self.lines.sheet("U-01005"))
        self.assertIn("它等你合进去才开工", self.lines.sheet("U-01002"))
        self.assertIn("没有：不等谁，也没有谁等你", self.lines.sheet("U-03013"))

    def test_pages_are_done_on_the_spot(self):
        text = self.office.sheet("U-10")
        for wanted in ("有页面的卡（T-11）分两轮：先接口和规则，再页面", "不留到收口", "`states` 里的每一个状态", "`checkState`", "扫 axe；在 390、768、1280 三种宽度", "T-11、T-12 写了 risk", "这块一合进来，就有安全专项审",
                       "red T-11 B-1109 B-1110\n", "照 `package/examples/supplier.json` 往库里放", "它的代码已经在你这份里"):
            self.assertIn(wanted, text)
        self.assertLess(text.index("red T-11 B-1101 "), text.index("red T-11 B-1109"), "页面在后")
        self.assertNotIn("green T-11 B-1101", text, "接头测试先不催")
        self.assertNotIn("安全专项审", self.office.sheet("U-08"))
        self.assertIn("性能专项审灌进大数据量", self.office.sheet("U-12"))
        self.assertNotIn("安全专项审", self.office.sheet("U-12"))
        plain = lines.of(package(units(row("U-02"), row("U-03"), lines=2))).sheet("U-03")
        for word in ("checkState", "axe", "页面那一轮", "专项审"):
            self.assertNotIn(word, plain, "没有页面、没有 risk 的块不写")

    def test_a_package_in_plain_words(self):
        """tests/office.py：给人看样子的那份，自己也没有漏的。"""
        sources, files = office()
        self.assertEqual([(p.what, p.where) for p in package(files, sources).check(8)], [])
        self.assertEqual((self.office.count, self.office.clash("U-03", "U-05"), self.office.clash("U-07", "U-10")), (5, "", "都写表 item"))

    def test_every_named_file_is_there(self):
        """派工单、排班里点名的 package/ 文件，包里都有。"""
        names = named.packed(self.pack) | {"roles/implementer.md"}
        for text in self.lines.pages().values():
            for word in re.findall(r"`package/([^`]+)`", text):
                if "…" not in word and not word.endswith("/"):
                    self.assertIn(word, names)


class Packed(Case):
    def run_tool(self, *args, **more):
        return self.ordexa("--root", str(self.root), *args, tool=self.tool, **more)

    def test_pack_carries_them(self):
        write(self.box / "资 料", BIG)
        self.tool = make_skill(self.box / "技 能") / "tool/ordexa.py"
        self.run_tool("init", str(self.box / "资 料"))
        write(self.root, {"construction/style/review.md": "样品：看过样板了"})
        self.run_tool("show", "lines", ok=1, says="还没有计划或任务卡")
        write(self.root / "package", SCHEDULED)
        write(self.root / "package", {"LINES.md": "手写的", "lines/U-99.md": "旧的"})
        said = self.run_tool("show", "lines", says=["# 施工排班", "提醒：排班：13 张卡", "提醒：有 2 对块"])
        for subject in ("model", "package"):
            self.run_tool("review", subject)
            self.answer()
            self.run_tool("review", subject)
        self.run_tool("pack", says="成包了")
        archive, = self.root.glob("*.zip")
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(str(self.box / "包"))
        box = self.box / "包/package"
        there = {p.relative_to(box).as_posix() for p in box.rglob("*") if p.is_file()}
        self.assertEqual(named.packed(plan.Package(base.Project(self.root))), there, "查漏时算的和成包真放的要一样")
        self.assertEqual((box / "LINES.md").read_text(encoding="utf-8").strip(), said.split("\n提醒：")[0].strip())
        self.assertNotIn("lines/U-99.md", there)
        self.assertIn("lines/U-01008.md", there)
        self.assertNotIn("lines/U-02003.md", there, "样板块在主线上做，没有派工单")
        self.assertIn("starter/tests/support/page.ts", there, "有页面又没写 starter，也带上两个助手")
        self.assertEqual([n for n in there if n.startswith("starter/")].__len__(), 2)

    def test_change_end_writes_them_again(self):
        files = chain(data=(7, 11))
        self.build(files, exam=False)
        root = self.root / "package"
        self.assertFalse((root / "LINES.md").exists())

        def to_line(package):
            write(package, {"lines/U-99.md": "旧的"})
        self.change("看看", to_line)
        self.assertTrue((root / "lines/U-07.md").is_file())
        self.assertFalse((root / "lines/U-99.md").exists())
        self.assertIn("最多同时 3 路", (root / "LINES.md").read_text(encoding="utf-8"))

        def straight(package):
            write(package, {k: v for k, v in chain().items() if k.startswith(("plan", "tasks/"))})
        said = self.change("排成一条", straight)
        self.assertFalse((root / "lines").exists(), "不开路了，派工单收走")
        self.assertIn("开几路都一样快，不开", (root / "LINES.md").read_text(encoding="utf-8"))
        self.assertNotIn("LINES.md", said)
        self.ordexa("check", says="没有漏的")
        self.ordexa("next")


if __name__ == "__main__":
    unittest.main()
