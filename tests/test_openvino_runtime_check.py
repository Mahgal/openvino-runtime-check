#!/usr/bin/env python3
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openvino_runtime_check import scan_python, scan_pin


def scan_text(code: str):
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "x.py"
        f.write_text(code)
        return scan_python(f)


class ScanTests(unittest.TestCase):
    def test_from_runtime_import(self):
        got = scan_text("from openvino.runtime import Core\n")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].replacement, "from openvino import Core")

    def test_plain_runtime_import(self):
        got = scan_text("import openvino.runtime\n")
        self.assertEqual(got[0].kind, "removed-import")

    def test_runtime_submodule_import(self):
        got = scan_text("from openvino.runtime import PartialShape, Type\n")
        self.assertEqual(got[0].replacement, "from openvino import PartialShape, Type")

    def test_type_undefined_via_alias(self):
        got = scan_text("import openvino as ov\nx = ov.Type.undefined\n")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].kind, "removed-enum")

    def test_type_dynamic_is_clean(self):
        got = scan_text("import openvino as ov\nx = ov.Type.dynamic\n")
        self.assertEqual(got, [])

    def test_modern_import_is_clean(self):
        got = scan_text("from openvino import Core\ncore = Core()\n")
        self.assertEqual(got, [])

    def test_comment_mention_not_flagged(self):
        got = scan_text("# migrated off openvino.runtime in 2025\nfrom openvino import Core\n")
        self.assertEqual(got, [])

    def test_string_mention_not_flagged(self):
        got = scan_text('msg = "openvino.runtime was removed"\n')
        self.assertEqual(got, [])

    def test_line_numbers(self):
        got = scan_text("import os\n\nfrom openvino.runtime import Core\n")
        self.assertEqual(got[0].line, 3)


class PinTests(unittest.TestCase):
    def pin(self, text):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "requirements.txt"
            f.write_text(text)
            return scan_pin(f)

    def test_pin_2026_5_breaks_now(self):
        spec, verdict = self.pin("openvino==2026.5.0\n")
        self.assertIn("break now", verdict)

    def test_old_pin_blocks_upgrade(self):
        spec, verdict = self.pin("openvino==2025.3.0\n")
        self.assertIn("blocks the upgrade", verdict)

    def test_unpinned(self):
        spec, verdict = self.pin("openvino\n")
        self.assertIn("unpinned", verdict)

    def test_no_pin(self):
        self.assertIsNone(self.pin("numpy>=1.26\n"))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "openvino_runtime_check.py"), *args],
                              capture_output=True, text=True)

    def test_demo_exit_1(self):
        p = self.run_cli("--demo")
        self.assertEqual(p.returncode, 1)
        self.assertIn("app.py:1", p.stdout)
        self.assertIn("model.py:4", p.stdout)
        self.assertNotIn("clean.py", p.stdout)

    def test_clean_dir_exit_0(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "ok.py").write_text("from openvino import Core\n")
            p = self.run_cli(td)
            self.assertEqual(p.returncode, 0)

    def test_missing_exit_2(self):
        p = self.run_cli("/nonexistent/nope")
        self.assertEqual(p.returncode, 2)

    def test_json(self):
        p = self.run_cli("--demo", "--json")
        data = json.loads(p.stdout)
        self.assertEqual(len(data["findings"]), 2)
        self.assertEqual(len(data["pins"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
