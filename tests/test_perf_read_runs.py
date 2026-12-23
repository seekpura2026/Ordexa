"""evidence.read_runs batch read: one for-each-ref plus one cat-file --batch (no per-record git process)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from support import REPO

sys.path.insert(0, str(REPO))

from ordexa import evidence  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}


def record_text(record, variant):
    encoded = json.dumps(record, ensure_ascii=False)
    if variant == 0:
        return "\n" + json.dumps(record, ensure_ascii=False, indent=2) + "\n\n"
    if variant == 1:
        return encoded + "\n"
    return encoded


class ReadRunsPerfTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="ordexa-read-runs-perf-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.git("init", "-q")

    def git(self, *args, data=None):
        env = dict(os.environ, **GIT_ENV)
        done = subprocess.run(["git"] + list(args), cwd=str(self.root), env=env, input=data,
                              capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return done.stdout

    def seed(self, records):
        """records: [(prefix, task, seq, text)] -> refs; two git calls total (hash-object, update-ref)."""
        blobs = self.root / ".seed-blobs"
        blobs.mkdir(exist_ok=True)
        paths, refs = [], []
        for index, (prefix, task, seq, text) in enumerate(records):
            path = blobs / "{:04d}.json".format(index)
            path.write_text(text, encoding="utf-8")
            paths.append(".seed-blobs/{:04d}.json".format(index))
            refs.append((prefix + task + "/{:04d}".format(seq), prefix, task, seq, text))
        oids = self.git("hash-object", "-w", "--stdin-paths",
                        data=("\n".join(paths) + "\n").encode("utf-8")).decode("ascii").split()
        self.assertEqual(len(oids), len(records))
        commands = ["update {} {}".format(row[0], oid) for row, oid in zip(refs, oids)]
        self.git("update-ref", "--stdin", data=("\n".join(commands) + "\n").encode("utf-8"))
        shutil.rmtree(str(blobs))
        return [(row[0], row[1], row[2], row[3], row[4], oid) for row, oid in zip(refs, oids)]

    def counting_git(self):
        calls = []
        real_git = evidence.git

        def wrapped(root, args, data=None, check=True):
            calls.append((list(args), data))
            return real_git(root, args, data=data, check=check)

        return calls, wrapped

    def test_read_runs_200_records_uses_two_git_calls_and_matches_semantics(self):
        rows, expected = [], {}
        for task, count in (("T-0001", 120), ("T-0002", 80)):
            for seq in range(1, count + 1):
                record = {"task": task, "seq": seq, "phase": "run",
                          "note": "line1\nline2 中文 {}".format(seq), "padding": "x" * (seq % 17)}
                rows.append((evidence.RUNS, task, seq, record_text(record, seq % 3)))
        for ref, prefix, task, seq, text, _oid in sorted(self.seed(list(reversed(rows))), key=lambda row: row[0]):
            parsed = json.loads(text)
            parsed["_ref"] = ref
            expected.setdefault(task, []).append(parsed)
        self.assertEqual(len(rows), 200)
        self.assertEqual(len(expected["T-0001"]), 120)
        self.assertEqual(len(expected["T-0002"]), 80)
        calls, wrapped = self.counting_git()
        with mock.patch.object(evidence, "git", new=wrapped):
            got = evidence.read_runs(self.root)
        self.assertEqual(got, expected)
        self.assertEqual(len(calls), 2, [args for args, _data in calls])
        self.assertEqual(calls[0][0][0], "for-each-ref")
        self.assertEqual(calls[1][0], ["cat-file", "--batch"])
        self.assertEqual(len(calls[1][1].decode("ascii").split()), 200)
        self.assertEqual(got["T-0001"][0]["_ref"], "refs/ordexa/runs/T-0001/0001")
        self.assertEqual(got["T-0001"][-1]["_ref"], "refs/ordexa/runs/T-0001/0120")
        self.assertEqual([r["seq"] for r in got["T-0001"]], list(range(1, 121)))
        self.assertEqual([r["seq"] for r in got["T-0002"]], list(range(1, 81)))
        for records in got.values():
            refs = [r["_ref"] for r in records]
            self.assertEqual(refs, sorted(refs))
            self.assertEqual(records[0]["note"], "line1\nline2 中文 {}".format(records[0]["seq"]))
            self.assertEqual(records[-1]["note"], "line1\nline2 中文 {}".format(records[-1]["seq"]))
        started = time.monotonic()
        again = evidence.read_runs(self.root)
        elapsed = time.monotonic() - started
        self.assertEqual(again, expected)
        self.assertLess(elapsed, 5.0)

    def test_prefix_milestones_custom_and_empty_refs_behavior(self):
        rows = [
            (evidence.RUNS, "T-0001", 1, record_text({"seq": 1, "task": "T-0001"}, 1)),
            (evidence.MILESTONES, "M1", 1, record_text({"seq": 1, "task": "M1"}, 0)),
            (evidence.MILESTONES, "M1", 2, record_text({"seq": 2, "task": "M1"}, 2)),
            (evidence.MILESTONES, "M2", 1, record_text({"seq": 1, "task": "M2"}, 1)),
            ("refs/ordexa/custom/", "X-0001", 1, record_text({"seq": 1, "task": "X-0001"}, 1)),
        ]
        self.seed(rows)
        calls, wrapped = self.counting_git()
        with mock.patch.object(evidence, "git", new=wrapped):
            task_runs = evidence.read_runs(self.root)
            milestone_runs = evidence.read_runs(self.root, evidence.MILESTONES)
            custom_runs = evidence.read_runs(self.root, "refs/ordexa/custom/")
            no_match = evidence.read_runs(self.root, "refs/ordexa/absent/")
        self.assertEqual(list(task_runs), ["T-0001"])
        self.assertEqual([(r["seq"], r["_ref"]) for r in milestone_runs["M1"]], [
            (1, "refs/ordexa/milestones/M1/0001"), (2, "refs/ordexa/milestones/M1/0002")])
        self.assertEqual([r["seq"] for r in milestone_runs["M2"]], [1])
        self.assertEqual(list(custom_runs), ["X-0001"])
        self.assertEqual(custom_runs["X-0001"][0]["_ref"], "refs/ordexa/custom/X-0001/0001")
        self.assertEqual(no_match, {})
        self.assertEqual(len(calls), 2 + 2 + 2 + 1, [args for args, _data in calls])
        self.assertEqual([args[0] for args, _data in calls].count("cat-file"), 3)

    def test_empty_repository_returns_empty_without_cat_file(self):
        calls, wrapped = self.counting_git()
        with mock.patch.object(evidence, "git", new=wrapped):
            self.assertEqual(evidence.read_runs(self.root), {})
            self.assertEqual(evidence.read_runs(self.root, evidence.MILESTONES), {})
        self.assertEqual(len(calls), 2)
        for args, _data in calls:
            self.assertEqual(args[0], "for-each-ref")

    def test_bad_batch_output_raises_actionable_errors(self):
        oid = "a" * 40
        ref = "refs/ordexa/runs/T-0001/0001"
        for payload, fragment in (
                (b"", "returned no output"),
                (oid.encode() + b" missing\n", "unexpected cat-file --batch header"),
                (oid.encode() + b" blob 50\nshort", "truncated cat-file --batch output"),
                (oid.encode() + b" blob 9\n{not json\n", "bad run record " + ref)):
            def fake_git(root, args, data=None, check=True, payload=payload):
                if args[0] == "for-each-ref":
                    return (ref + " " + oid + "\n").encode("ascii")
                if args[0] == "cat-file":
                    self.assertEqual(args, ["cat-file", "--batch"])
                    self.assertEqual(data, (oid + "\n").encode("ascii"))
                    return payload
                raise AssertionError(args)

            with mock.patch.object(evidence, "git", new=fake_git):
                with self.assertRaises(OrdexaError) as caught:
                    evidence.read_runs(self.root)
            finding = caught.exception.findings[0]
            self.assertEqual(finding.code, "S01", payload)
            self.assertEqual(finding.location, "git cat-file", payload)
            self.assertIn(fragment, finding.message, payload)

    def test_write_run_sequence_still_works_with_batched_read(self):
        written = [evidence.write_run(self.root, "T-0003", {"phase": "run", "ok": True}) for _ in range(3)]
        self.assertEqual([r["seq"] for r in written], [1, 2, 3])
        runs = evidence.read_runs(self.root)["T-0003"]
        self.assertEqual([r["seq"] for r in runs], [1, 2, 3])
        self.assertEqual([r["_ref"] for r in runs], [
            "refs/ordexa/runs/T-0003/0001", "refs/ordexa/runs/T-0003/0002", "refs/ordexa/runs/T-0003/0003"])
        self.assertTrue(all(r["task"] == "T-0003" and r["runner"].startswith("ordexa ") for r in runs))
        self.assertEqual(evidence.git(self.root, ["cat-file", "-t", "refs/ordexa/runs/T-0003/0003"]).strip(), b"blob")


if __name__ == "__main__":
    unittest.main()
