"""templates/adapters/junit_check.py: build/smoke/p95 checks driven through the JUnit adapter (no external network)."""
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from support import REPO

sys.path.insert(0, str(REPO))

from ordexa import junit  # noqa: E402

TEMPLATE = REPO / "templates" / "adapters" / "junit_check.py"
AWS_EXAMPLE = "AKIA" + "ABCDEFGHIJKLMNOP"


class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        code = {"/ok": 200, "/created": 201, "/missing": 404, "/error": 500}.get(self.path, 404)
        body = b"ok\n"
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def load_template():
    spec = importlib.util.spec_from_file_location("junit_check_template", str(TEMPLATE))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TemplateCase(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ordexa-adapter-template-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)
        self.report = self.root / "report.xml"

    def run_cli(self, *args, report_env=None, env=None, timeout=30):
        full_env = dict(os.environ)
        full_env.pop("ORDEXA_REPORT", None)
        for key in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
            full_env.pop(key, None)
        full_env["NO_PROXY"] = full_env["no_proxy"] = "127.0.0.1,localhost"
        if report_env is not None:
            full_env["ORDEXA_REPORT"] = report_env
        if env:
            full_env.update(env)
        return subprocess.run([sys.executable, "-I", str(TEMPLATE)] + [str(x) for x in args],
                              cwd=str(self.root), capture_output=True, text=True, encoding="utf-8",
                              timeout=timeout, env=full_env)

    def parsed(self, path=None):
        path = Path(path) if path is not None else self.report
        self.assertTrue(path.is_file(), "report was not written: " + str(path))
        report = junit.parse_report(path.read_bytes())
        self.assertEqual(junit.validate(report), [])
        return report

    def start_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop)
        return "http://127.0.0.1:{}".format(server.server_address[1])


class BuildTests(TemplateCase):

    def test_build_pass_multiple_tokens_and_single_line_summary(self):
        done = self.run_cli("build", "--token", "SC_0001", "--token", "SC_0012", "--report", self.report,
                            "--", sys.executable, "-c", "print('built ok')")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, done.stdout)
        self.assertIn("build", lines[0])
        self.assertIn("passed", lines[0])
        report = self.parsed()
        self.assertEqual(set(report["by_token"]), {"SC_0001", "SC_0012"})
        self.assertEqual(report["counts"]["total"], 2)
        self.assertEqual(report["counts"]["failed"], 0)
        for token, case in report["by_token"].items():
            self.assertEqual(case["status"], "passed")
            self.assertEqual(case["classname"], "check")
            self.assertEqual(case["name"], "build [{}]".format(token))

    def test_build_failure_reports_exit_code_and_redacted_truncated_tail(self):
        code = (
            "import sys\n"
            "print('BEGIN_MARKER ' + 'x' * 5000)\n"
            "print('Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123456789')\n"
            "print('api_key=supersecretvalue123')\n"
            "print('password: hunter2')\n"
            "print('KEY " + AWS_EXAMPLE + "')\n"
            "print('ghp_' + 'A' * 36)\n"
            "print('long token ' + 'ab12' * 10)\n"
            "print('END_MARKER')\n"
            "raise SystemExit(3)\n"
        )
        done = self.run_cli("build", "--token", "SC_0001", "--token", "SC_0002", "--report", self.report,
                            "--", sys.executable, "-c", code)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("failed", done.stdout)
        report = self.parsed()
        self.assertEqual(set(report["by_token"]), {"SC_0001", "SC_0002"})
        case = report["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertEqual(case["type"], "AssertionError")
        self.assertIn("exit code 3", case["message"])
        text = case["text"]
        self.assertIn("END_MARKER", text)
        self.assertNotIn("BEGIN_MARKER", text)
        self.assertLessEqual(len(text), 500)
        for secret in ("abcdefghijklmnopqrstuvwxyz0123456789", "supersecretvalue123", "hunter2",
                       AWS_EXAMPLE, "ghp_" + "A" * 36, "ab12ab12ab12"):
            self.assertNotIn(secret, text)
        self.assertIn("[redacted]", text)
        other = report["by_token"]["SC_0002"]
        self.assertEqual(other["status"], "failed")
        self.assertEqual(other["message"], case["message"])
        self.assertEqual(other["text"], case["text"])

    def test_build_timeout_is_a_failure_report(self):
        started = time.monotonic()
        done = self.run_cli("build", "--token", "SC_0001", "--report", self.report, "--timeout", "0.3",
                            "--", sys.executable, "-c",
                            "import time; print('started', flush=True); time.sleep(10)")
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertEqual(case["type"], "AssertionError")
        self.assertIn("timed out", case["message"])
        self.assertIn("0.3", case["message"])

    def test_build_control_characters_do_not_break_the_report(self):
        code = "import sys; sys.stdout.write('before\\x00\\x01 after\\n'); raise SystemExit(1)"
        done = self.run_cli("build", "--token", "SC_0001", "--report", self.report,
                            "--", sys.executable, "-c", code)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        report = self.parsed()  # junit.parse_report rejects NUL characters
        self.assertIn("after", report["by_token"]["SC_0001"]["text"])

    def test_build_bad_arguments_exit_2_without_writing_a_report(self):
        build = [sys.executable, "-c", "pass"]
        cases = [
            ["build", "--token", "SC_0001", "--report", str(self.report)],
            ["build", "--token", "SC_0001", "--report", str(self.report), "--"],
            ["build", "--report", str(self.report), "--"] + build,
            ["build", "--token", "sc_0001", "--report", str(self.report), "--"] + build,
            ["build", "--token", "SC_1a", "--report", str(self.report), "--"] + build,
            ["build", "--token", "SC_0001", "--token", "SC_0001", "--report", str(self.report), "--"] + build,
            ["build", "--token", "SC_0001", "--report", str(self.report), "--nope", "1", "--"] + build,
            ["build", "--token", "SC_0001", "--report", str(self.report), "--timeout", "0", "--"] + build,
            ["build", "--token", "SC_0001", "--report", str(self.report), "--timeout", "abc", "--"] + build,
            ["build", "--token", "SC_0001", "--report", str(self.report), "--timeout", "inf", "--"] + build,
            ["build", "--token", "SC_0001", "--report", str(self.report), "extra", "--"] + build,
            ["build", "--token", "SC_0001", "--report", "", "--"] + build,
            ["lint", "--token", "SC_0001", "--report", str(self.report)],
            ["build", "--token", "SC_0001", "--"] + build,
        ]
        for args in cases:
            if self.report.exists():
                self.report.unlink()
            done = self.run_cli(*args)
            self.assertEqual(done.returncode, 2, (args, done.stdout, done.stderr))
            self.assertFalse(self.report.exists(), args)
            self.assertTrue(done.stderr.strip(), args)

    def test_report_from_environment_flag_precedence_and_equals_form(self):
        env_report = self.root / "env-report.xml"
        done = self.run_cli("build", "--token", "SC_0001", "--", sys.executable, "-c", "pass",
                            report_env=str(env_report))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.parsed(env_report)["by_token"]["SC_0001"]["status"], "passed")
        self.assertFalse(self.report.exists())
        other_env = self.root / "other-env.xml"
        done = self.run_cli("build", "--token=SC_0002", "--report=" + str(self.report),
                            "--", sys.executable, "-c", "pass", report_env=str(other_env))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.parsed(self.report)["by_token"]["SC_0002"]["status"], "passed")
        self.assertFalse(other_env.exists())

    def test_report_write_failure_exits_2(self):
        as_dir = self.root / "report-dir"
        as_dir.mkdir()
        done = self.run_cli("build", "--token", "SC_0001", "--report", as_dir,
                            "--", sys.executable, "-c", "pass")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("cannot write report", done.stderr)
        self.assertTrue(as_dir.is_dir())
        self.assertFalse(list(as_dir.iterdir()))
        missing = self.root / "missing" / "sub" / "report.xml"
        done = self.run_cli("build", "--token", "SC_0001", "--report", missing,
                            "--", sys.executable, "-c", "pass")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertFalse(missing.exists())

    def test_help_is_usage_with_exit_zero(self):
        done = self.run_cli("--help")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("usage:", done.stdout)
        self.assertIn("SC_0001", done.stdout)
        self.assertIn("Exit codes", done.stdout)


class SmokeTests(TemplateCase):

    def test_smoke_2xx_default_and_exact_status(self):
        base = self.start_server()
        done = self.run_cli("smoke", "--token", "SC_0001", "--report", self.report,
                            "--url", base + "/ok", "--url", base + "/created", "--expect-status", "2xx")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(done.stdout.strip().splitlines()), 1)
        self.assertIn("passed", done.stdout)
        report = self.parsed()
        case = report["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "passed")
        self.assertEqual(case["classname"], "check")
        self.assertEqual(case["name"], "smoke [SC_0001]")
        self.report.unlink()
        done = self.run_cli("smoke", "--token", "SC_0002", "--report", self.report,
                            "--url", base + "/created", "--expect-status", "201")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.parsed()["by_token"]["SC_0002"]["status"], "passed")
        self.report.unlink()
        done = self.run_cli("smoke", "--token", "SC_0003", "--report", self.report, "--url", base + "/ok")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.parsed()["by_token"]["SC_0003"]["status"], "passed")

    def test_smoke_failure_lists_urls_and_statuses(self):
        base = self.start_server()
        done = self.run_cli("smoke", "--token", "SC_0001", "--report", self.report,
                            "--url", base + "/ok", "--url", base + "/missing", "--url", base + "/error",
                            "--expect-status", "200")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertEqual(case["type"], "AssertionError")
        self.assertIn("2 of 3", case["message"])
        self.assertIn("/missing", case["text"])
        self.assertIn("404", case["text"])
        self.assertIn("500", case["text"])
        self.assertIn("expected 200", case["text"])
        self.assertNotIn("/ok:", case["text"])

    def test_smoke_follows_redirects_by_default_and_matches_final_status(self):
        base = self.start_server()
        done = self.run_cli("smoke", "--token", "SC_0001", "--report", self.report,
                            "--url", base + "/redirect", "--expect-status", "200")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.parsed()["by_token"]["SC_0001"]["status"], "passed")
        self.report.unlink()
        done = self.run_cli("smoke", "--token", "SC_0001", "--report", self.report,
                            "--url", base + "/redirect", "--expect-status", "3xx")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertIn("/redirect", case["text"])
        self.assertIn("status 200", case["text"])
        self.assertIn("expected 3xx", case["text"])

    def test_smoke_connection_error_is_failure(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = "http://127.0.0.1:{}/health".format(port)
        done = self.run_cli("smoke", "--token", "SC_0001", "--report", self.report,
                            "--url", url, "--timeout", "2")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertEqual(case["type"], "AssertionError")
        self.assertIn("/health", case["text"])

    def test_smoke_bad_arguments_exit_2_without_report(self):
        base = self.start_server()
        smoke = ["smoke", "--token", "SC_0001", "--report", str(self.report)]
        cases = [
            smoke,
            smoke + ["--url", "ftp://127.0.0.1/x"],
            smoke + ["--url", "http://"],
            smoke + ["--url", "not-a-url"],
            smoke + ["--url", base + "/ok", "--expect-status", "abc"],
            smoke + ["--url", base + "/ok", "--expect-status", "6xx"],
            smoke + ["--url", base + "/ok", "--expect-status", "20x"],
            smoke + ["--url", base + "/ok", "--timeout", "0"],
            smoke + ["--url", base + "/ok", "--", sys.executable, "-c", "pass"],
            ["smoke", "--report", str(self.report), "--url", base + "/ok"],
            ["smoke", "--token", "SC_0001", "--url", base + "/ok"],
        ]
        for args in cases:
            if self.report.exists():
                self.report.unlink()
            done = self.run_cli(*args)
            self.assertEqual(done.returncode, 2, (args, done.stdout, done.stderr))
            self.assertFalse(self.report.exists(), args)
            self.assertTrue(done.stderr.strip(), args)


class P95Tests(TemplateCase):

    def test_p95_pass_and_failure_threshold_details(self):
        done = self.run_cli("p95", "--token", "SC_0001", "--report", self.report,
                            "--max-ms", "10000", "--samples", "3", "--timeout", "5",
                            "--", sys.executable, "-c", "import time; time.sleep(0.005)")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(done.stdout.strip().splitlines()), 1)
        report = self.parsed()
        case = report["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "passed")
        self.assertEqual(case["name"], "p95 [SC_0001]")
        self.report.unlink()
        done = self.run_cli("p95", "--token", "SC_0001", "--report", self.report,
                            "--max-ms", "0.5", "--samples", "2", "--timeout", "5",
                            "--", sys.executable, "-c", "import time; time.sleep(0.02)")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertEqual(case["type"], "AssertionError")
        self.assertIn("p95", case["message"])
        self.assertIn("exceeds", case["message"])
        self.assertIn("max", case["message"])
        self.assertIn("samples=2", case["text"])
        self.assertIn("max_ms=0.50", case["text"])
        self.assertIn("p95=", case["text"])
        self.assertIn("times_ms=[", case["text"])

    def test_p95_nonzero_exit_timeout_and_spawn_error_are_failures(self):
        done = self.run_cli("p95", "--token", "SC_0001", "--report", self.report,
                            "--max-ms", "1000", "--samples", "3", "--timeout", "5",
                            "--", sys.executable, "-c", "import sys; sys.exit(4)")
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertIn("sample 1", case["message"])
        self.assertIn("exit code 4", case["message"])
        self.report.unlink()
        started = time.monotonic()
        done = self.run_cli("p95", "--token", "SC_0001", "--report", self.report,
                            "--max-ms", "1000", "--samples", "1", "--timeout", "0.3",
                            "--", sys.executable, "-c", "import time; time.sleep(10)")
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertIn("timed out", case["message"])
        self.report.unlink()
        done = self.run_cli("p95", "--token", "SC_0001", "--report", self.report,
                            "--max-ms", "1000", "--samples", "1",
                            "--", str(self.root / "does-not-exist"))
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        case = self.parsed()["by_token"]["SC_0001"]
        self.assertEqual(case["status"], "failed")
        self.assertIn("could not start", case["message"])

    def test_p95_bad_arguments_exit_2_without_report(self):
        p95 = ["p95", "--token", "SC_0001", "--report", str(self.report)]
        command = ["--", sys.executable, "-c", "pass"]
        cases = [
            p95 + ["--samples", "1"] + command,
            p95 + ["--max-ms", "0"] + command,
            p95 + ["--max-ms", "-1"] + command,
            p95 + ["--max-ms", "nan"] + command,
            p95 + ["--max-ms", "inf"] + command,
            p95 + ["--max-ms", "abc"] + command,
            p95 + ["--max-ms", "10", "--samples", "0"] + command,
            p95 + ["--max-ms", "10", "--samples", "-1"] + command,
            p95 + ["--max-ms", "10", "--samples", "1.5"] + command,
            p95 + ["--max-ms", "10", "--samples", "abc"] + command,
            p95 + ["--max-ms", "10", "--timeout", "0"] + command,
            p95 + ["--max-ms", "10"],
            p95 + ["--max-ms", "10", "--"],
            ["p95", "--max-ms", "10", "--"] + [sys.executable, "-c", "pass"],
        ]
        for args in cases:
            if self.report.exists():
                self.report.unlink()
            done = self.run_cli(*args)
            self.assertEqual(done.returncode, 2, (args, done.stdout, done.stderr))
            self.assertFalse(self.report.exists(), args)
            self.assertTrue(done.stderr.strip(), args)

    def test_p95_boundary_and_nearest_rank_algorithm(self):
        module = load_template()
        self.assertEqual(module.p95_ms([10.0]), 10.0)
        self.assertEqual(module.p95_ms([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 10)
        self.assertEqual(module.p95_ms(list(range(1, 21))), 19)  # ceil(19.0) -> index 18
        self.assertEqual(module.p95_ms(list(range(1, 101))), 95)  # ceil(95.0) -> index 94
        self.assertEqual(module.p95_ms([1, 2]), 2)  # ceil(1.9) -> index 1
        self.assertEqual(module.p95_ms([5, 1, 4, 2, 3]), 5)
        values = iter([0.010, 0.020, 0.030])
        calls = []

        def fake(command, timeout):
            calls.append((list(command), timeout))
            return {"elapsed": next(values), "returncode": 0, "timeout": False, "error": None, "output": ""}

        module.run_command = fake
        passed, message, details = module.check_p95(["cmd"], 30.0, 3, 5)
        self.assertTrue(passed, message)
        self.assertEqual(details, "")
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0], (["cmd"], 5))
        values = iter([0.010, 0.020, 0.030])
        failed, message, details = module.check_p95(["cmd"], 29.5, 3, 5)
        self.assertFalse(failed)
        self.assertIn("30.00", message)
        self.assertIn("29.50", message)
        self.assertIn("times_ms=[10.00, 20.00, 30.00]", details)
        self.assertIn("samples=3", details)
        self.assertIn("max_ms=29.50", details)


class HelperTests(TemplateCase):

    def test_redaction_and_tail_helpers(self):
        module = load_template()
        raw = ("Authorization: Bearer abcDEF123.456\n"
               "api_key=supersecret\n"
               "password: hunter2\n"
               "token=abc123\n"
               "KEY " + AWS_EXAMPLE + "\n"
               "ghp_" + "A" * 36 + "\n"
               "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.signaturePART123\n"
               "long " + "ab12" * 10 + "\n"
               "ordinary short text stays\n")
        redacted = module._redact(raw)
        for secret in ("abcDEF123.456", "supersecret", "hunter2", "abc123", AWS_EXAMPLE,
                       "ghp_" + "A" * 36, "eyJhbGciOiJIUzI1NiJ9", "ab12ab12ab12"):
            self.assertNotIn(secret, redacted)
        self.assertIn("Bearer [redacted]", redacted)
        self.assertIn("[redacted]", redacted)
        self.assertIn("ordinary short text stays", redacted)
        tail = module._tail("A" * 2000 + "END")
        self.assertEqual(tail, "..." + "A" * 494 + "END")
        self.assertEqual(len(tail), 500)
        tail2 = module._tail("B" * 1000 + " Bearer " + "S" * 40 + " tail-end")
        self.assertNotIn("S" * 32, tail2)
        self.assertIn("Bearer [redacted]", tail2)
        self.assertTrue(tail2.endswith("tail-end"))


if __name__ == "__main__":
    unittest.main()
