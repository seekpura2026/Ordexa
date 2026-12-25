#!/usr/bin/env python3
"""Ordexa：带着 AI 从一份 PRD 走到能部署的系统。只需要记住 next。

环境变量（都可以不设）：
  ORDEXA_TIMEOUT       每条命令最多跑几秒，默认 1800
  ORDEXA_PORTS         测试用的端口范围，例如 4200-4239；默认由系统挑
  ORDEXA_WORKERS       测试分几路同时跑，默认 4，但不超过处理器个数的一半；开着几路业务就平分
  ORDEXA_COMPOSE_NAME  开发用容器的项目名，默认按主仓库的位置算
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # 包里的 tool/ 也在清单里，不能多出缓存文件
sys.path.insert(0, str(Path(__file__).resolve().parent))

import parallel  # noqa: E402
import release  # noqa: E402
import review  # noqa: E402
import show  # noqa: E402
import swap  # noqa: E402
import work  # noqa: E402
from base import TOOL, Project, Refusals, Refuse, Usage  # noqa: E402
from state import next_step, progress  # noqa: E402

RECORDED = {"exam", "red", "green", "refactor", "proof", "done", "close", "verify", "rehearse", "merge"}


def parser():
    top = argparse.ArgumentParser(prog="ordexa.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--root", help="工作目录；在导出的包里不用写")
    commands = top.add_subparsers(dest="command", metavar="命令")

    def add(name, text, *arguments):
        one = commands.add_parser(name, help=text, description=text)
        for flags, options in arguments:
            one.add_argument(*flags, **options)

    behaviors = (["behaviors"], {"nargs": "*", "metavar": "B-…"})
    task = (["task"], {"metavar": "T-…"})
    add("next", "说清现在在哪、下一步做什么")
    add("init", "建出包的工作目录", (["source"], {"metavar": "资料目录"}))
    add("check", "查漏", (["step"], {"nargs": "?", "type": int, "choices": range(1, 9), "metavar": "步骤 1-8"}))
    add("pack", "成包")
    add("exam", "考测试工具")
    add("red", "看到测试因为断言失败", task, behaviors)
    add("green", "测试不变，全过", task, behaviors)
    add("refactor", "整理之后再跑这张卡的全部测试", task, (["--none"], {"dest": "reason", "metavar": "理由"}))
    add("proof", "行为早就成立时，弄坏代码证明测试抓得住", (["behavior"], {"metavar": "B-…"}), (["--break"], {"dest": "patch", "required": True, "metavar": "补丁"}))
    add("review", "写评审请求；交回后核对", (["subject"], {"metavar": "S-…|model|package"}))
    add("done", "关卡", task, (["--tests-changed"], {"dest": "reason", "metavar": "理由"}))
    add("close", "收口", (["what"], {"metavar": "U-…|S-…"}))
    add("verify", "最后的全量")
    add("line", "主线上：开一路或几路；在一路里：把主线的新东西合进来", (["units"], {"nargs": "*", "metavar": "U-…"}))
    add("merge", "把写完的一路合进主线", (["what"], {"metavar": "U-…"}))
    add("rehearse", "部署演练")
    add("audit", "终审")
    add("change", "改包", (["phase"], {"choices": ["begin", "end"]}), (["why"], {"nargs": "?", "metavar": "为什么"}))
    add("reopen", "重开一张卡", task, (["why"], {"metavar": "为什么"}), (["--tidy"], {"action": "store_true", "help": "行为没错，只改写法：不用新的失败测试"}))
    add("show", "打印一张卡或一块业务的行为、接口、库表；lines 是排班", (["what"], {"metavar": "T-…|U-…|lines"}))
    add("status", "打印进度，生成 PROGRESS.md")
    return top


def find_root(given):
    if given:
        return Path(given)
    if TOOL.name == "tool" and TOOL.parent.name == "package":
        return TOOL.parent.parent
    return Path.cwd()


def run(project, args):
    name = args.command
    building_only = RECORDED | {"audit", "change", "reopen", "line"}
    if name in building_only and not project.building:
        raise Usage(f"{name} 要在解压出来的包里用；这里没有 package/MANIFEST.json")
    if project.building:
        parallel.right_place(project, name, getattr(args, "task", None), getattr(args, "behavior", None))
    if name == "next":
        return next_step(project)
    if name == "check":
        return release.check(project, args.step)
    if name == "pack":
        return release.pack(project)
    if name == "exam":
        return work.exam(project)
    if name in ("red", "green"):
        return getattr(work, name)(project, args.task, args.behaviors)
    if name in ("refactor", "done"):
        return getattr(work, name)(project, args.task, args.reason)
    if name == "proof":
        return work.proof(project, args.behavior, args.patch)
    if name == "review":
        return review.review(project, args.subject)
    if name == "close":
        return work.close(project, args.what)
    if name == "line":
        return parallel.line(project, args.units)
    if name == "merge":
        return parallel.merge(project, args.what)
    if name == "verify":
        return work.verify(project)
    if name == "rehearse":
        return release.rehearse(project)
    if name == "audit":
        return review.audit(project)
    if name == "change":
        if args.phase == "begin" and not (args.why or "").strip():
            raise Usage('写上原因：change begin "为什么"')
        return release.change_begin(project, args.why) if args.phase == "begin" else release.change_end(project)
    if name == "reopen":
        return release.reopen(project, args.task, args.why, args.tidy)
    if name == "show":
        return show.show(project, args.what)
    text = progress(project)
    if project.construction.is_dir():
        project.write(project.construction / "PROGRESS.md", text)
    return text


def main(argv):
    argv = list(argv)
    if "--root" in argv[1:]:  # 写在命令后面也认
        at = argv.index("--root")
        argv = argv[at:at + 2] + argv[:at] + argv[at + 2:]
    top = parser()
    args = top.parse_args(argv)
    if not args.command:
        top.print_help()
        return 2
    project = None
    try:
        root = find_root(args.root)
        if args.command == "init":
            print(release.init(root, args.source))
            return 0
        project = Project(root)
        if not project.package.is_dir():
            raise Usage(f"{project.root} 里没有 package/。出包先运行 init <资料目录> --root <工作目录>")
        if project.building and project.has_repo():
            swap.recover(project)
        text, code = run(project, args), 0
        if project.building and args.command == "review":
            parallel.sweep_reviewed(project)
        if project.building and args.command in ("review", "audit"):  # 在等谁变了，进度页的头一行跟着变；随下次记录一起提交
            project.write(project.construction / "PROGRESS.md", progress(project))
        if args.command not in ("next", "status", "show") and not (args.command == "check" and project.building):
            text += "\n\n" + next_step(project)
    except (Refuse, Refusals) as error:
        items = [error] if isinstance(error, Refuse) else error.items
        text = "\n\n".join(item.text() for item in items[:20])
        if len(items) > 20:
            text += f"\n\n还有 {len(items) - 20} 处，先改上面这些。"
        if project and args.command in RECORDED and project.has_repo():
            what = getattr(args, "task", None) or getattr(args, "what", None) or getattr(args, "behavior", None)
            project.log(args.command, ok=False, **({"task": what} if what else {}), why=[f"{i.name}：{i.what[:200]}" for i in items[:10]])
        code = 1
    except Usage as error:
        text, code = f"用不了：{error}", 2
    print(text)
    for note in project.notes if project else []:
        print("提醒：" + note)
    if project and project.skipped_log_lines:
        print(f"提醒：日志里有 {project.skipped_log_lines} 行读不出来，跳过了")
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
