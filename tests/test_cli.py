"""What somebody sees who has just installed Pelquin: python3 tests/test_cli.py. It needs neither Docker nor virtax."""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def pelquin(*words):
    r = subprocess.run([sys.executable, "-m", "pelquin.cli", *words], cwd=ROOT, env={"PATH": "/nowhere"}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
    return r.returncode, r.stdout, r.stderr


class Beginner(unittest.TestCase):
    def test_help(self):
        for words in ((), ("help",), ("--help",)):
            code, out, _ = pelquin(*words)
            self.assertEqual(code, 0)
            self.assertIn("pelquin debug MACHINE FILE:LINE", out)
        self.assertEqual(pelquin("debgu")[0], 1)

    def test_no_vx(self):
        for words in (("debug", "m", "/a.py:1"), ("clean",), ("leave", "m")):
            code, _, err = pelquin(*words)
            self.assertEqual((code, len(err.strip().splitlines())), (1, 1), err)
            self.assertIn("not on the PATH", err)
        code, out, err = pelquin("check")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("no    vx is on the PATH", out)

    def test_not_a_line(self):
        for where in ("/a.py", "/a.py:", "/a.py:x", ":3", "/a.py:0"):
            code, _, err = pelquin("debug", "m", where)
            self.assertEqual(code, 2)
            self.assertIn("is not FILE:LINE", err)

    def test_the_extension_can_be_packed(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([sys.executable, f"{ROOT}/vscode/build.py", f"{folder}/p.vsix"], check=True, capture_output=True)
            with zipfile.ZipFile(f"{folder}/p.vsix") as z:
                self.assertTrue({"extension.vsixmanifest", "[Content_Types].xml", "extension/package.json", "extension/extension.js"} <= set(z.namelist()))


if __name__ == "__main__":
    unittest.main()
