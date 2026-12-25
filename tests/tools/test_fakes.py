"""两套网页模板：外面服务的替身跟着网站起、跟着停，各看各的；从 api.json 生成的类型用得上。

要 node、pnpm、Chromium、Docker 和网络（pnpm types 现拿工具），见 tests/README.md。
"""
import json
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_starters  # noqa: E402
from support import REPO, write  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases/fakes"


class Fakes(test_starters.Starter):
    def tested(self, starter):
        self.prepare(starter, [CASES / "both", CASES / starter])
        self.sh("pnpm typecheck && pnpm lint")
        for layer, names in (("api", ("B-461", "B-462")), ("e2e", ("B-471", "B-472"))):
            files = [p.relative_to(self.root).as_posix() for p in sorted(self.root.glob(f"tests/{layer}/code*"))]
            report, code, env = self.layer(layer, *files)
            self.assertEqual((self.statuses(report), code, report.problems), (dict.fromkeys(names, "passed"), 0, []), report.tests)
            self.assertEqual(list(Path(tempfile.gettempdir()).glob(f"ordexa-fakes-{env['ORDEXA_RUN']}*")), [])

    def opened(self):
        """open 打印假服务在哪；演示数据和人都从那里看；停了它也停。"""
        port = str(test_starters.quiet_range(1))
        process = self.by_hand(["node", "scripts/open.mjs"], E2E_PORT=port)
        end = time.monotonic() + 90
        while "按 Ctrl-C 停" not in self.output():
            self.assertIsNone(process.poll(), self.output())
            self.assertLess(time.monotonic(), end, self.output())
            time.sleep(0.2)
        place = re.search(r"假的短信服务在 http://127\.0\.0\.1:(\d+)，收到的都在这里看：(\S+)", self.output())
        with urllib.request.urlopen(place.group(2)) as reply:
            sent, = json.load(reply)
        self.assertIn(f"员工：账号 13800000009，密码 验证码 {sent['body']['code']}", self.output())
        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(20), 0, self.output())
        self.assert_clean([port, place.group(1)], wait=5)

    def types(self):
        """pnpm types 照 api.json 写出 lib/api-types.ts，过得了模板自己的检查；用错了字段就不过。"""
        use = "import type { operations } from './api-types'\nexport const wanted: operations['createRequest']['requestBody']['content']['application/json'] = "
        write(self.root, {"lib/wanted.ts": use + "{ item: 'pen', quantity: 1 }\n"})
        self.sh("pnpm types && pnpm typecheck && pnpm lint")
        write(self.root, {"lib/wanted.ts": use + "{ item: 'pen', quantity: '1' }\n"})
        with self.assertRaisesRegex(AssertionError, "lib/wanted.ts.*TS2322"):
            self.sh("pnpm typecheck")

    def test_same_variable(self):
        """两个假服务都要给同一个变量：值一样可以，不一样就说清是哪两个文件。不用开网站。"""
        self.root.mkdir()
        write(self.root, {"scripts/fakes.mjs": (REPO / "starters/node-next/scripts/fakes.mjs").read_text(encoding="utf-8")})

        def start(**files):
            write(self.root, {f"scripts/fakes/{k}.mjs": f"export const name = '{k}'\n{v}\nexport default () => ({{}})\n" for k, v in files.items()})
            return subprocess.run(["node", "-e", "import('./scripts/fakes.mjs').then((m) => m.startFakes()).then(({ env }) => console.log(env.KEY), (e) => console.log(e.message))"],
                                  cwd=str(self.root), stdout=subprocess.PIPE, text=True).stdout.strip()
        one = "export const env = 'A_URL', also = { KEY: 'x' }"
        self.assertEqual(start(a=one, b="export const env = 'B_URL', also = { KEY: 'x' }"), "x")
        for b, variable in (("export const env = 'B_URL', also = { KEY: 'y' }", "KEY"), ("export const env = 'A_URL'", "A_URL"), ("export const env = 'KEY'", "KEY"), ("export const env = 'B_URL', also = { A_URL: 'http://x' }", "A_URL")):
            with self.subTest(b):
                self.assertEqual(start(a=one, b=b), f"假服务里有两个 {variable}，值不一样：scripts/fakes/a.mjs 和 b.mjs。改掉其中一个")

    def test_node_next(self):
        self.tested("node-next")
        self.opened()
        self.types()

    def test_node_fastify_next(self):
        self.tested("node-fastify-next")
        self.opened()
        self.types()


if __name__ == "__main__":
    unittest.main()
