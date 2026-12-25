#!/usr/bin/env python3
"""几条骗得过去的路，和 next 原地打转的地方：每条一个测试。跑起来的项目用 test_parallel 的 Several。"""
import json
import shutil
import unittest

import context  # noqa: F401
import test_parallel as several
from base import Project
from state import State
from support import Case, behavior, card, git, lines_package, write

FOUR = "B-014 是 1 | __import__('four').v == 1\n"
JOINT = "B-017 三交给四 | os.path.exists('src/three.py') and getattr(__import__('three'), 'w', 0) == 1\n"


def edit_json(package, name, edit):
    data = json.loads((package / name).read_text(encoding="utf-8"))
    write(package, {name: edit(data) or data})


class Lines(several.Several):
    def write_at(self, unit, files):
        write(self.place(unit), files)

    def steps(self, unit, *rows):
        for row in rows:
            self.at(unit, *row)

    def finish(self, unit, task):
        self.steps(unit, ("green", task), ("refactor", task, "--none", "短"), ("done", task))

    def three(self, w=1):
        self.write_at("U-03", {"src/three.py": "v = 0\n", "tests/three.check": "B-013 是 1 | __import__('three').v == 1\n"})
        self.at("U-03", "red", "T-03")
        self.write_at("U-03", {"src/three.py": f"v = 1\nw = {w}\n"})
        self.finish("U-03", "T-03")

    def four(self, tests=FOUR + JOINT):
        self.write_at("U-04", {"src/four.py": "v = 0\n", "tests/four.check": tests})
        self.at("U-04", "red", "T-04")
        self.write_at("U-04", {"src/four.py": "v = 1\n"})
        self.finish("U-04", "T-04")

    def commit_at(self, unit, files, why):
        root = self.place(unit) if unit else self.root
        write(root, files)
        git(root, "add", "-A")
        git(root, "commit", "-qm", why)

    def state(self):
        return State(Project(self.root))

    def clash(self):
        """两路都改了 src/shared.py，U-03 先合。"""
        self.commit_at("", {"src/shared.py": "a = 1\n"}, "共用的")
        self.both("U-03", "U-04")
        for unit, n in (("U-03", 3), ("U-04", 4)):
            self.commit_at(unit, {"src/shared.py": f"a = {n}\n"}, f"T-0{n} 改了共用的")
        self.ordexa("merge", "U-03")


class Waiting(Lines):
    """接头测试 B-017 归 T-04，等 T-03。"""
    joint, saved = "T-03", "joints"

    def test_not_a_red(self):
        """还没等到对方的接头测试，自己重开的卡、别的卡，都不能拿它当红灯。"""
        self.ordexa("line", "U-04", "U-05")
        self.four()
        self.at("U-04", "reopen", "T-04", "F1 负数也放行了")
        self.at("U-04", "red", "T-04", "B-017", ok=1, says=["没先失败", "B-017 等 U-03", "证明不了"])
        for step in (("refactor", "T-04", "--none", "短"), ("done", "T-04")):
            self.at("U-04", *step, ok=1, says="没先失败")
        self.ordexa("merge", "U-04", ok=1, says="还有卡没关：T-04")
        self.write_at("U-04", {"tests/four.check": FOUR.replace("== 1", "== 2") + JOINT})
        self.at("U-04", "red", "T-04", "B-014", "B-017", says="因为断言失败了")
        self.write_at("U-04", {"src/four.py": "v = 2\n"})
        self.finish("U-04", "T-04")
        self.ordexa("merge", "U-04", says="接头测试 B-017 等 U-03")
        self.walk("U-05")
        self.at("U-05", "line")
        self.at("U-05", "reopen", "T-05", "少了一种情形")
        self.at("U-05", "red", "T-05", "B-017", ok=1, says=["B-017 等 U-03", "本来就红着"])

    def test_both_sides_again(self):
        """两边都合过，又都重开：又变成在等，谁先做完谁先合，后合的接上。"""
        self.ordexa("line", "U-03", "U-04")
        self.three()
        self.four()
        self.ordexa("merge", "U-03")
        self.ordexa("merge", "U-04")
        self.assertEqual(self.state().waits("B-017"), [])
        self.change("w 要写成 2", lambda package: edit_json(package, "acceptance.json", lambda rows: [{**b, "then": "w 是 2"} if b["id"] in ("B-013", "B-017") else b for b in rows]))
        self.ordexa("line", "U-03", "U-04")
        self.write_at("U-04", {"tests/four.check": FOUR + JOINT.replace("== 1", "== 2")})
        self.at("U-04", "red", "T-04", says="B-017 等 U-03")
        self.write_at("U-03", {"tests/three.check": "B-013 是 1 | __import__('three').v == 1 and __import__('three').w == 2\n"})
        self.at("U-03", "red", "T-03")
        self.write_at("U-03", {"src/three.py": "v = 1\nw = 2\n"})
        self.finish("U-03", "T-03")
        self.ordexa("merge", "U-03", says=["合进主线了", "B-017 归 T-04，那张卡重开着"])
        self.at("U-04", "line", says=["B-017 等的 U-03 到了"])
        self.finish("U-04", "T-04")
        self.ordexa("merge", "U-04", says="合进主线了")
        self.assertEqual(self.state().tasks["T-04"].behaviors["B-017"], "green")

    def test_reopened_when_the_other_side_is_here(self):
        """对方到了以后重开自己的卡：`next` 先叫 red，照它走到底，不绕回来。"""
        self.ordexa("line", "U-03", "U-04")
        self.three(2)
        self.four()
        self.ordexa("merge", "U-03")
        self.at("U-04", "line", says="B-017 等的 U-03 到了")
        self.at("U-04", "reopen", "T-04", "接头没接上")
        self.at("U-04", "next", says=["第 1 步", "B-017", "做完运行：python3 package/tool/ordexa.py red T-04 B-017"])
        self.at("U-04", "red", "T-04", "B-017", says="green T-04")
        self.write_at("U-04", {"src/three.py": "v = 1\nw = 1\n"})
        for step, then in ((("green", "T-04"), "refactor T-04"), (("refactor", "T-04", "--none", "短"), "done T-04"), (("done", "T-04"), "merge U-04")):
            self.at("U-04", *step, says=then)

    def test_guarded_while_the_owner_is_reopened(self):
        """主人那张卡重开着，它的接头测试一样不许改松。"""
        self.ordexa("line", "U-03", "U-04")
        self.four()
        self.ordexa("merge", "U-04")
        self.three(2)
        self.ordexa("reopen", "T-04", "F1 别的毛病")
        self.at("U-03", "line")
        self.at("U-03", "reopen", "T-03", "名字看不懂", "--tidy")
        self.write_at("U-03", {"tests/four.check": FOUR + "B-017 三交给四 | True\n"})
        self.at("U-03", "refactor", "T-03")
        self.at("U-03", "done", "T-03", ok=1, says=["测试变了", "tests/four.check"])

    def test_borrowed_then_dropped(self):
        """借来的行为后来被改包删掉：不用再借，每条命令照常说话。"""
        self.ordexa("line", "U-03", "U-04")
        self.four()
        self.ordexa("merge", "U-04")
        self.three(2)
        self.ordexa("merge", "U-03", ok=1, says="接头没接上")
        self.at("U-03", "line")
        self.at("U-03", "reopen", "T-03", "接头没接上")
        self.at("U-03", "red", "T-03", "B-017")

        def drop(package):
            edit_json(package, "plan.json", lambda plan: plan.update(handoffs=[]))
            edit_json(package, "acceptance.json", lambda rows: [b for b in rows if b["id"] != "B-017"])
            path = package / "tasks/T-04.md"
            write(package, {"tasks/T-04.md": path.read_text(encoding="utf-8").replace("B-014, B-017", "B-014")})
        self.change("不要这个联动了", drop)
        self.at("U-03", "line", says="合进来了")
        for step in ("next", "status"):
            self.assertNotIn("Traceback", self.at("U-03", step))
        self.at("U-03", "refactor", "T-03", "--none", "短")
        self.at("U-03", "done", "T-03", says="关了")

    def test_told_after_a_conflict(self):
        """解完冲突再运行 line，一样提醒接头等的对方到了。"""
        self.commit_at("", {"src/shared.py": "a = 1\n"}, "共用的")
        self.ordexa("line", "U-03", "U-04")
        self.three(2)
        self.four()
        for n in (3, 4):
            self.commit_at(f"U-0{n}", {"src/shared.py": f"a = {n}\n"}, "共用的")
        self.ordexa("merge", "U-03")
        self.at("U-04", "line", ok=1, says="要手工解")
        self.write_at("U-04", {"src/shared.py": "a = 7\n"})
        git(self.place("U-04"), "add", "-A")
        self.at("U-04", "line", says=["合进来了", "接头测试 B-017 等的 U-03 到了"])


class Damaged(Lines):
    """日志里有一行不是工具写的。"""
    joint, saved = "T-03", "joints"

    def spoil(self, root, *rows):
        path = root / "construction/log.jsonl"
        path.write_text("".join(path.read_text(encoding="utf-8").splitlines(True)[:1] + [r + "\n" for r in rows] + path.read_text(encoding="utf-8").splitlines(True)[1:]), encoding="utf-8")

    def test_every_command_tells_the_line(self):
        self.spoil(self.root, "7", '"字"', "[]", "null", "{}", '{"n": 1')
        for args in (("next",), ("status",), ("line", "U-04")):
            said = self.ordexa(*args, says=["construction/log.jsonl 第 2、3、4、5、6、7 行", "删掉"])
            self.assertNotIn("Traceback", said)

    def test_inside_a_line(self):
        """主线的日志坏了一行，在一路里读到它也说清楚；合并照样合。"""
        self.ordexa("line", "U-03")
        self.spoil(self.root, "7")
        git(self.root, "commit", "-qam", "日志坏了一行")
        said = self.at("U-03", "next", says=["主线", "第 2 行", "删掉"])
        self.assertNotIn("Traceback", said)
        self.three()
        self.ordexa("merge", "U-03", says=["合进主线了", "第 2 行"])


class Dropped(Lines):
    joint, saved = "T-05", "dropped"

    def test_who_it_waited_for_is_gone(self):
        """等的那块被改包删掉：change end 就拦，叫人改接头；改好了才收尾。"""
        self.ordexa("line", "U-04")
        self.four(FOUR + JOINT.replace("three", "five"))
        self.ordexa("merge", "U-04")
        self.ordexa("change", "begin", "这一块不做了")
        package = self.root / "package"

        def cut(plan):
            plan["handoffs"] = []
            plan["starts"][1]["units"] = [u for u in plan["starts"][1]["units"] if u["id"] != "U-05"]
        edit_json(package, "plan.json", cut)
        edit_json(package, "acceptance.json", lambda rows: [b for b in rows if b["id"] != "B-015"])
        (package / "tasks/T-05.md").unlink()
        self.ordexa("change", "end", ok=1, says=["B-017", "没有哪块交给它了", "handoffs"])
        edit_json(package, "acceptance.json", lambda rows: [b for b in rows if b["id"] != "B-017"])
        write(package, {"tasks/T-04.md": (package / "tasks/T-04.md").read_text(encoding="utf-8").replace("B-014, B-017", "B-014")})
        self.ordexa("change", "end", says="包改好了")


class Reviewed(Lines):
    """T-04 动钱，合进来就单独评；它的接头测试还在等 U-03。"""
    joint, saved = "T-03", "reviewed"

    def files(self):
        files = lines_package(self.joint)
        files["tasks/T-04.md"] = card("T-04", "B-014, B-017", "T-02", files="src/four.py, tests/four.check", risk="money")
        return files

    def test_reviewers_write_while_merging(self):
        """请求里写明哪条接头还在等。合的时候评审放进新文件，不作废；改了已有的文件才作废。"""
        self.ordexa("line", "U-04", "U-05")
        self.four()
        self.ordexa("merge", "U-04")
        self.ordexa("review", "U-04")
        self.assertIn("接头测试 B-017 等 U-03", self.request("reviews/U-04/1-engineering"))
        flag, folder = self.box / "写哪", self.root.resolve() / "construction/reviews/U-04/1-engineering"
        write(self.place("U-05"), {"src/five.py": "v = 0\n", "tests/five.check": f"B-015 是 1 | (os.path.exists({str(flag)!r}) and open(open({str(flag)!r}).read(), 'a').write('x')) is not None and __import__('five').v == 1\n"})
        self.at("U-05", "red", "T-05")
        self.write_at("U-05", {"src/five.py": "v = 1\n"})
        self.finish("U-05", "T-05")
        old = (folder / "REQUEST.md").read_text(encoding="utf-8")
        flag.write_text(str(folder / "REQUEST.md"))
        self.ordexa("merge", "U-05", ok=1, says="合不进来")
        write(folder, {"REQUEST.md": old})
        flag.write_text(str(folder / "shot-1.jpg"))
        self.ordexa("merge", "U-05", says="合进主线了")
        self.assertTrue((folder / "shot-1.jpg").exists())


class ByHand(Lines):
    def test_merged_by_hand(self):
        """自己合了主线、没有登记的，merge 一律退回，叫运行 line：冲突记号留着的拦下，改过意思的行为从头来，评审请求里看得到。"""
        self.clash()

        def edit(package):
            path = package / "acceptance.json"
            write(package, {"acceptance.json": path.read_text(encoding="utf-8").replace('"title": "行为 B-014"', '"title": "改过意思的 B-014"')})
        self.change("意思改了", edit)
        self.at("U-04", "line", ok=1, says="要手工解")
        there, back = self.place("U-04"), ["没有登记", "在那一路里运行", "ordexa.py line"]
        git(there, "commit", "-qam", "带着记号就提交了")
        self.ordexa("merge", "U-04", ok=1, says=back)
        self.at("U-04", "line", ok=1, says=["冲突的记号", "src/shared.py"])
        self.commit_at("U-04", {"src/shared.py": "a = 7\nsneaked = 1\n"}, "解好了")
        self.ordexa("merge", "U-04", ok=1, says=back)
        self.at("U-04", "next", says=["还没跟上主线", "ordexa.py line"])
        self.at("U-04", "line", says="合进来了")
        self.ordexa("merge", "U-04", ok=1, says="还有卡没关：T-04")
        self.walk("U-04", want=2)
        self.ordexa("merge", "U-04", says="合进主线了")
        self.ordexa("review", "S-1", ok=1)
        self.walk_here("U-05")
        self.ordexa("close", "U-05")
        self.ordexa("review", "S-1")
        self.assertIn("解冲突", self.request("reviews/S-1/1-engineering"))

    def test_main_renamed(self):
        """主线分支后来改了名、切了分支：一路里照样合得到它。"""
        self.clash()
        git(self.root, "branch", "-M", "zhuxian")
        self.at("U-04", "line", ok=1, says="src/shared.py")
        git(self.place("U-04"), "merge", "--abort")
        git(self.root, "switch", "-q", "-c", "build")
        self.commit_at("", {"src/side.py": "b = 1\n"}, "只在新分支上有")
        self.at("U-04", "line", ok=1, says="src/shared.py")
        self.assertTrue((self.place("U-04") / "src/side.py").exists())


class Guarded(Lines):
    shared = several.Catching.shared

    def test_own_and_reopened(self):
        """解冲突时少了的旧行：自己的、别人的、别人那张卡正重开着的，都拦。"""
        three, four = self.shared()
        there = self.place("U-04")

        def solve(text, **more):
            write(there, {"tests/共用.check": text})
            git(there, "add", "-A")
            self.at("U-04", "line", **more)
        solve(f"{three}\nB-014 共用的 | True\n", ok=1, says=["少了自己关过的测试 1 行", four])
        git(there, "merge", "--abort")
        self.ordexa("reopen", "T-03", "F2 名字看不懂", "--tidy")
        self.at("U-04", "line", ok=1, says="要手工解")
        solve(f"B-013 共用的 | True\n{four}\n", ok=1, says=["少了别的块的测试 1 行", three])
        solve(f"{three}\n{four}\n", says="合进来了")
        self.commit_at("U-04", {"tests/共用.check": f"B-013 共用的 | True\n{four}\n"}, "又改松")
        self.ordexa("merge", "U-04", ok=1, says=["合不进来", "tests/共用.check"])

    def test_own_line_made_red_again(self):
        """自己重新 red 过的那几行算自己改的：解冲突时不叫人放回旧的。"""
        three, four = self.shared()
        there, five = self.place("U-04"), "B-015 共用的 | __import__('five').v == 1"
        write(there, {"tests/共用.check": f"{three}\n{four}\n"})
        git(there, "add", "-A")
        self.at("U-04", "line")
        self.ordexa("merge", "U-04")
        self.ordexa("reopen", "T-04", "F1 应该是 4")
        self.ordexa("line", "U-04", "U-05")
        self.write_at("U-05", {"src/five.py": "v = 0\n", "tests/共用.check": f"{three}\n{four}\n{five}\n"})
        self.at("U-05", "red", "T-05")
        self.write_at("U-05", {"src/five.py": "v = 1\n"})
        self.finish("U-05", "T-05")
        new = four.replace("== 1", "== 4")
        self.write_at("U-04", {"tests/共用.check": f"{three}\n{new}\n"})
        self.at("U-04", "red", "T-04", "B-014")
        self.write_at("U-04", {"src/four.py": "v = 4\n"})
        self.at("U-04", "green", "T-04")
        self.ordexa("merge", "U-05")
        self.at("U-04", "line", ok=1, says="要手工解")
        write(there, {"tests/共用.check": f"{three}\n{new}\n{five}\n"})
        git(there, "add", "-A")
        self.at("U-04", "line", says="合进来了")
        self.steps("U-04", ("refactor", "T-04", "--none", "短"), ("done", "T-04"))
        self.ordexa("merge", "U-04", says="合进主线了")


class Told(Lines):
    """next 和各条命令说的话照着做得通。"""

    def test_new_card_in_a_merged_unit(self):
        """早就合完的块又加了一张卡，由它交数据：按卡算，还没到。"""
        self.both("U-03")
        self.ordexa("merge", "U-03")

        def add(package):
            def plan(data):
                data["starts"][1]["units"][1]["tasks"].append("T-07")
                data["handoffs"] = [{"id": "H-01", "kind": "data", "from": "T-07", "to": "T-04", "what": "写进库的 w", "behaviors": ["B-018"]}]
            edit_json(package, "plan.json", plan)
            edit_json(package, "acceptance.json", lambda rows: rows + [behavior("B-018"), behavior("B-019")])
            write(package, {"tasks/T-04.md": (package / "tasks/T-04.md").read_text(encoding="utf-8").replace("behaviors: B-014", "behaviors: B-014, B-018"),
                            "tasks/T-07.md": card("T-07", "B-019", "T-03", files="src/seven.py, tests/seven.check")})
        self.change("U-03 多一张卡，交数据给 U-04", add)
        self.ordexa("line", "U-04")
        self.write_at("U-04", {"src/four.py": "v = 0\n", "tests/four.check": FOUR + JOINT.replace("three", "seven").replace("B-017", "B-018")})
        self.at("U-04", "red", "T-04", says="B-018 等 U-03")
        self.write_at("U-04", {"src/four.py": "v = 1\n"})
        self.finish("U-04", "T-04")
        self.ordexa("merge", "U-04", says=["合进主线了", "B-018 等 U-03"])

    def test_half_done_on_main(self):
        """主线上有卡做到一半，不许开路，next 叫先做完它。"""
        write(self.root, {"src/three.py": "v = 0\n", "tests/three.check": "B-013 是 1 | __import__('three').v == 1\n"})
        self.ordexa("red", "T-03")
        for units in (("U-04",), ("U-03", "U-04")):
            self.ordexa("line", *units, ok=1, says=["开不了路", "主线上 T-03 做到一半"])
        self.ordexa("next", says="green T-03")

    def test_owner_reopened_can_be_borrowed(self):
        """主人那张卡正重开着，别的路带坏了它的测试：可以借。"""
        self.both("U-03", "U-04")
        self.commit_at("U-04", {"src/three.py": "v = 9\n"}, "顺手动了")
        self.ordexa("merge", "U-03")
        self.ordexa("reopen", "T-03", "F1 少了一种情形")
        there = self.place("U-04")
        self.at("U-04", "line", ok=1, says="src/three.py")
        write(there, {"src/three.py": "v = 9\n"})
        git(there, "add", "-A")
        self.at("U-04", "line")
        self.at("U-04", "reopen", "T-04", "带坏了 B-013")
        self.at("U-04", "red", "T-04", "B-013", says="借来当 T-04 的红灯了")

    def test_reopened_line_catches_up(self):
        """合完的那一路里看过进度，记录目录是脏的：重开它照样跟上主线。没跟上的不说收口。"""
        self.both("U-03", "U-04")
        self.ordexa("merge", "U-03")
        self.at("U-03", "status")
        self.ordexa("reopen", "T-03", "F1 少了一种情形")
        self.ordexa("line", "U-03", says="U-03 开好了")
        self.at("U-03", "next", says=["T-03 重开了", "F1 少了一种情形"])
        self.walk("U-03", want=5)
        self.ordexa("merge", "U-03", says="也收口了")
        self.commit_at("U-03", {"notes.txt": "x\n"}, "随手记的")
        self.ordexa("reopen", "T-03", "F2 又少一种")
        self.ordexa("merge", "U-03", ok=1, says="合不进来")
        self.assertFalse(self.state().tasks["T-03"].closed)
        self.commit_at("U-03", {"src/three.py": "v = 6\n"}, "在合完的那一路里又动了")
        self.commit_at("", {"src/three.py": "v = 7\n"}, "主线上也动了")
        said = self.ordexa("line", "U-03", says=["还没跟上主线", "src/three.py"])
        self.assertNotIn("U-03 开好了", said)

    def test_broken_package_in_a_line(self):
        """一路里把 acceptance.json 写坏了：主线照样说得出话，只说它动了 package/，别的路照合。"""
        self.both("U-03", "U-04")
        path = self.place("U-04") / "package/acceptance.json"
        path.write_text(path.read_text(encoding="utf-8")[:-20], encoding="utf-8")
        self.ordexa("next", says=["merge U-03", "U-04 动了 package/acceptance.json"])
        self.ordexa("merge", "U-04", ok=1, says=["合不进来", "U-04 那一路动了 package/"])
        self.ordexa("merge", "U-03", says="合进主线了")

    def test_small_things(self):
        """一路里的总数按主线算；代码目录不见了，next 叫重新摆；改完包进度页跟着变；叫重做的带上编号；进程数写错说一句话。"""
        self.ordexa("line", "U-03", "U-04", "U-05")
        self.at("U-03", "status", says="开着 3 路")
        self.walk("U-04")
        self.walk("U-05")
        self.env["ORDEXA_WORKERS"] = "abc"
        self.ordexa("merge", "U-04", ok=2, says=["ORDEXA_WORKERS", "abc"])
        del self.env["ORDEXA_WORKERS"]
        self.ordexa("merge", "U-04")
        self.ordexa("merge", "U-05")
        shutil.rmtree(str(self.place("U-03")))
        self.assertIn("做完运行：python3 package/tool/ordexa.py line U-03", self.ordexa("next", says="不见了"))
        self.ordexa("line", "U-03")
        self.walk("U-03")
        self.ordexa("merge", "U-03")
        self.ordexa("reopen", "T-04", "少了一种情形")
        self.ordexa("next", says="red T-04 B-014")

        def edit(package):
            path = package / "acceptance.json"
            write(package, {"acceptance.json": path.read_text(encoding="utf-8").replace('"title": "行为 B-013"', '"title": "改过意思的 B-013"')})
        self.change("意思改了", edit)
        self.assertIn("**卡关了 3/6 张", (self.root / "construction/PROGRESS.md").read_text(encoding="utf-8"))


class Helpers(Lines):
    def files(self):
        files = lines_package()
        files["design/pages/P-01.md"] = "---\nid: P-01\nroute: /\ntitle: x\nroles: x\nrequirements: R-001\noperations:\nstates: 默认\n---\n"
        files["commands.json"]["test"]["e2e"] = {"run": "true", "kind": "playwright", "files": ["tests/e2e/*.spec.ts"]}
        return files

    def helpers(self, n):
        return {f"tests/support/{name}.ts": f"export const {what} = {n}\n" for name, what in (("page", "checkState"), ("axe", "expectNoA11yViolations"))}

    def exam(self, root):
        """没有真的 Playwright：照工具的写法记一条考过了。"""
        project = Project(root)
        state = State(project)
        project.log("exam", layers=state.exam_key(), helpers=state.helpers(), commit=project.head(), run="runs/fake")
        project.commit("exam", ["construction"])

    def setUp(self):
        Case.setUp(self)
        self.build(self.files(), exam=False)
        self.commit_at("", self.helpers(1), "助手")
        self.exam(self.root)
        self.first_start()
        self.card_two()
        self.ordexa("close", "U-02")
        self.passed("U-02")
        self.ordexa("rehearse")

    def test_both_changed(self):
        """两路各改了一个页面助手、各考过：后合的退回，写明 line、exam、再合；照做就合得进。"""
        self.ordexa("line", "U-03", "U-04")
        for unit, name in zip(("U-03", "U-04"), self.helpers(2)):
            self.commit_at(unit, {name: self.helpers(2)[name]}, "改助手")
            self.exam(self.place(unit))
            self.walk(unit)
        self.ordexa("merge", "U-03")
        said = self.ordexa("merge", "U-04", ok=1, says="页面助手")
        told = said.split("怎么改：")[1]
        self.assertTrue(-1 < told.find("ordexa.py line") < told.find("ordexa.py exam"), told)
        self.at("U-04", "line")
        self.exam(self.place("U-04"))
        self.ordexa("merge", "U-04", says="合进主线了")


class OneByOne(Case):
    """单线：收口过的块重开了，要再收口一次；收口没过，next 说清重开谁。"""

    def test_reopened_unit_closes_again(self):
        self.load("asked")
        self.answer()
        self.ordexa("review", "U-02")
        write(self.root, {"tests/plain.check": "没有编号的老测试 | app.stock == 5\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "老测试")
        good = self.T2[1]["src/app.py"]
        self.ordexa("reopen", "T-02", "名字看不懂", "--tidy")
        write(self.root, {"src/app.py": good.replace("stock = 5", "stock = 6").replace("return stock", "return 5")})
        self.ordexa("refactor", "T-02")
        self.assertIn("ordexa.py close U-02", self.ordexa("done", "T-02"), "done 只跑这一块的，带坏了 T-01 的看不出来")
        self.ordexa("close", "S-1", ok=1, says="没收口")
        self.ordexa("close", "U-02", ok=1, says=["B-001 断言失败", "red T-02 B-001"])
        self.ordexa("next", says=["U-02 上次没过", "B-001", "red T-02 B-001", "reopen T-02"])
        self.ordexa("reopen", "T-02", "带坏了 B-001")
        self.ordexa("red", "T-02", "B-001", says="借来当 T-02 的红灯了")
        write(self.root, {"src/app.py": good})
        for step in ("green", "refactor", "done"):
            self.ordexa(step, "T-02")
        self.ordexa("close", "U-02", says="收口了")

    def test_plain_old_test(self):
        """红的只有没编号的老测试：next 说走 reopen --tidy，照做就收得了口。"""
        self.load("asked")
        self.commit_plain()
        good = self.T2[1]["src/app.py"]
        self.ordexa("reopen", "T-02", "名字看不懂", "--tidy")
        write(self.root, {"src/app.py": good + "left = 0\n"})
        self.ordexa("refactor", "T-02")
        self.ordexa("done", "T-02")
        self.ordexa("close", "U-02", ok=1, says=["别的测试红了", "--tidy"])
        said = self.ordexa("next", says=["U-02 上次没过", "没有编号的老测试", "--tidy"])
        self.assertIn('reopen T-02 "带坏了没有编号的老测试" --tidy', said.split("做完运行：")[1])
        self.ordexa("reopen", "T-02", "带坏了没有编号的老测试", "--tidy")
        write(self.root, {"src/app.py": good})
        self.ordexa("refactor", "T-02", "--none", "放回去")
        self.ordexa("done", "T-02")
        self.ordexa("close", "U-02", says="收口了")

    def commit_plain(self):
        write(self.root, {"tests/plain.check": "没有编号的老测试 | not hasattr(app, 'left')\n"})
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "老测试")


if __name__ == "__main__":
    unittest.main()
