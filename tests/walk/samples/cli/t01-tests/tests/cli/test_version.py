import os
import subprocess
import tempfile
import unittest


def installed(folder):
    """做好的那一个文件，在一个干净的用户目录里跑。"""
    subprocess.run(["sh", "scripts/build.sh", folder], check=True)

    def supplies(*args):
        done = subprocess.run([os.path.join(folder, "supplies"), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=20,
                              env={"PATH": os.environ["PATH"], "HOME": folder, "PYTHONIOENCODING": "utf-8"})
        return done.returncode, done.stdout, done.stderr
    return supplies


class Version(unittest.TestCase):
    def test_version(self):
        """B-001 报得出是哪一版"""
        with tempfile.TemporaryDirectory() as folder:
            code, out, err = installed(folder)("--version")
        self.assertRegex(out, r"^supplies \d+\.\d+\.\d+$")
        self.assertEqual((code, err), (0, ""))
