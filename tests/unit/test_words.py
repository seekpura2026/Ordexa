"""说明、话术、模板里写的文件名、小节、命令、JSON，都对得上真的。"""
import json
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO / "tool"))
import ordexa  # noqa: E402
import surfaces  # noqa: E402

LONGEST = 7000   # 一份说明不超过这么多字
COMING = {"tool/look.cjs"}   # 说明先写了、另一路正在做的；合进来就把这里清空
PLAN = sorted((REPO / "guides/plan").glob("*.md"))
BUILD = sorted((REPO / "guides/build").glob("*.md"))
WORDS = [REPO / "SKILL.md", *PLAN, *BUILD, *sorted((REPO / "roles").glob("*.md"))]


def read(path):
    return path.read_text(encoding="utf-8")


def spot(path, text, at):
    return f"{path.relative_to(REPO)}:{text.count(chr(10), 0, at) + 1}"


def headings(path):
    return [m.group(1).strip() for m in re.finditer(r"^#+ +(.+)$", read(path), re.M)]


class Words(unittest.TestCase):
    def test_guides_are_not_too_long(self):
        self.assertEqual({p.name: len(read(p)) for p in [*PLAN, *BUILD] if len(read(p)) > LONGEST}, {})

    def test_named_guides_and_roles_exist(self):
        """写着 7-lines.md、reviewer-look.md 的，真有这一份。"""
        known, lost = {p.name for p in WORDS}, []
        for path in WORDS:
            for m in re.finditer(r"(?<![\w/.-])((?:<skill>/|package/)?(?:guides/(?:plan|build)/|guide/|roles/)?((?:\d[a-z]?-|reviewer-|final-|package-)[a-z]+\.md))", read(path)):
                if m.group(2) not in known:
                    lost.append(f"{spot(path, read(path), m.start())} {m.group(1)}")
        self.assertEqual(lost, [])

    def test_named_files_of_the_skill_exist(self):
        lost = []
        for path in WORDS:
            for m in re.finditer(r"<skill>/([\w./-]+)", read(path)):
                if m.group(1) not in COMING and not (REPO / m.group(1).rstrip(".")).exists():
                    lost.append(f"{spot(path, read(path), m.start())} {m.group(1)}")
        self.assertEqual(lost, [])

    def test_sections_the_tool_points_at(self):
        """next 说“读哪一份的哪一节”，那一节真有。"""
        lost = []
        for path in sorted((REPO / "tool").glob("*.py")):
            for m in re.finditer(r'guide\("([\w-]+)"((?:, "[^"]+")+)\)', read(path)):
                there = headings(REPO / f"guides/build/{m.group(1)}.md")
                lost += [f"{path.name} {m.group(1)} {s}" for s in re.findall(r'"([^"]+)"', m.group(2)) if s not in there]
        self.assertEqual(lost, [])

    def test_sections_the_words_point_at(self):
        """写着 `某某.md` 的“某一节”、第几节的，那一节真有。"""
        at, lost = {p.name: p for p in WORDS}, []
        for path in WORDS:
            for m in re.finditer(r"`(?:[\w<>/]*/)?([\w-]+\.md)` ?(?:的|第) ?(?:“([^”]+)”|(\d+) 节)", read(path)):
                if m.group(1) not in at:
                    continue
                there = headings(at[m.group(1)])
                if not any(m.group(2) in h if m.group(2) else h.startswith(m.group(3) + ".") for h in there) and not (m.group(2) and f"**{m.group(2)}" in read(at[m.group(1)])):
                    lost.append(f"{spot(path, read(path), m.start())} {m.group(0)}")
        self.assertEqual(lost, [])

    def test_commands_exist(self):
        known = set(next(a for a in ordexa.parser()._actions if getattr(a, "choices", None)).choices)
        lost = []
        for path in [*WORDS, *sorted((REPO / "templates").rglob("*.md"))]:
            for m in re.finditer(r"ordexa\.py (?:--root \S+ )?([a-z]+)", read(path)):
                if m.group(1) not in known:
                    lost.append(f"{spot(path, read(path), m.start())} {m.group(1)}")
        self.assertEqual(lost, [])

    def test_json_examples_parse(self):
        lost = []
        for path in WORDS:
            for m in re.finditer(r"^( *)```json\n(.*?)^ *```", read(path), re.M | re.S):
                body = re.sub(r"\{…\}", "{}", m.group(2)).strip()
                if not body.startswith(("{", "[")):
                    continue   # 从一份大 JSON 里截出来的一小段
                try:
                    json.loads(body)
                except ValueError as error:
                    lost.append(f"{spot(path, read(path), m.start())} {error}")
        self.assertEqual(lost, [])

    def test_surfaces_example(self):
        """第 1 步的例子只写那一步该写的几项，used 写得对；模板里的每一项，说明里都讲到。"""
        text = read(REPO / "guides/plan/1-sources.md")
        rows = json.loads(re.search(r'```json\n(\[\{"id": "admin".*?)```', text, re.S).group(1))
        for row in rows:
            self.assertEqual(list(row), ["id", "title", "used", "who", "enter"])
            self.assertIn(row["used"], surfaces.USED)
        said = "".join(map(read, PLAN))
        self.assertEqual([k for k in json.loads(read(REPO / "templates/surfaces.json"))[0] if f"`{k}`" not in said and f'"{k}"' not in said], [])


if __name__ == "__main__":
    unittest.main()
