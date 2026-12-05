from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.sourcetether.checker import MAX_BYTES, check_markdown


class SnippetTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name).resolve()
        self.doc = self.root / "README.md"
        self.source = self.root / "example.py"
        self.source.write_text("first = 1\nsecond = 2\nthird = 3\n", encoding="utf-8")

    def compare(self, options, body, *, fence="```", diff=False):
        options = {"file": "example.py", **options}
        self.doc.write_text("<!-- sourcetether: " + json.dumps(options) + " -->\n\n" +
                            fence + "python\n" + body + "\n" + fence + "\n", encoding="utf-8")
        return check_markdown(self.root, self.doc, diff)

    def test_entire_file(self):
        self.assertEqual((1, []), self.compare({}, "first = 1\nsecond = 2\nthird = 3"))

    def test_tilde_fence_and_inclusive_lines(self):
        self.assertEqual((1, []), self.compare({"lines": [2, 3]}, "second = 2\nthird = 3", fence="~~~~"))

    def test_region_and_dedent(self):
        self.source.write_text("# tether:start demo\n    first = 1  \n    second = 2\n# tether:end demo\n", encoding="utf-8")
        options = {"region": "demo", "dedent": True}
        self.assertEqual((1, []), self.compare(options, "first = 1\nsecond = 2"))

    def test_drift_outputs_no_source_by_default(self):
        checked, result = self.compare({"lines": [1, 1]}, "first = 5")
        self.assertEqual(1, checked)
        self.assertEqual(("drift", ()), (result[0].code, result[0].diff))

    def test_opt_in_diff(self):
        _, result = self.compare({"lines": [1, 1]}, "first = 5", diff=True)
        self.assertIn("-first = 5", result[0].diff)
        self.assertIn("+first = 1", result[0].diff)

    def test_reject_range_beyond_source(self):
        _, result = self.compare({"lines": [2, 4]}, "something")
        self.assertIn("outside", result[0].message)

    def test_reject_non_integer_and_ambiguous_selectors(self):
        _, result = self.compare({"lines": [True, 2]}, "something")
        self.assertIn("integer", result[0].message)
        _, result = self.compare({"lines": [1, 2], "region": "sample"}, "something")
        self.assertIn("not both", result[0].message)

    def test_reject_duplicate_region(self):
        self.source.write_text("# tether:start x\na\n# tether:end x\n# tether:start x\nb\n", encoding="utf-8")
        _, result = self.compare({"region": "x"}, "a")
        self.assertIn("exactly one", result[0].message)

    def test_reject_parent_traversal_and_drive(self):
        _, result = self.compare({"file": "../elsewhere.txt"}, "text")
        self.assertIn("inside", result[0].message)
        _, result = self.compare({"file": "C:/elsewhere.txt"}, "text")
        self.assertIn("repository-relative", result[0].message)
        _, result = self.compare({"file": "example.py\x00"}, "text")
        self.assertIn("repository-relative", result[0].message)

    @unittest.skipUnless(os.name != "nt", "symlink creation may need privileges on Windows")
    def test_reject_symlink(self):
        (self.root / "alias.py").symlink_to(self.source)
        _, result = self.compare({"file": "alias.py"}, "text")
        self.assertIn("symlinks", result[0].message)

    def test_reject_oversized_source(self):
        self.source.write_bytes(b"a" * (MAX_BYTES + 1))
        _, result = self.compare({}, "a")
        self.assertIn("exceeds", result[0].message)

    def test_unannotated_fence_ignores_literal_directive(self):
        self.doc.write_text(
            "````text\n<!-- sourcetether: {} -->\n```\n````\n", encoding="utf-8"
        )
        self.assertEqual((0, []), check_markdown(self.root, self.doc))

    def test_unclosed_or_unattached_annotation(self):
        self.doc.write_text('<!-- sourcetether: {"file":"example.py"} -->\n```python\n', encoding="utf-8")
        self.assertIn("unclosed", check_markdown(self.root, self.doc)[1][0].message)
        self.doc.write_text('<!-- sourcetether: {"file":"example.py"} -->\ntext\n', encoding="utf-8")
        self.assertIn("must precede", check_markdown(self.root, self.doc)[1][0].message)

    def test_invalid_json_and_missing_file(self):
        self.doc.write_text("<!-- sourcetether: {x} -->\n```python\npass\n```\n", encoding="utf-8")
        self.assertIn("valid JSON", check_markdown(self.root, self.doc)[1][0].message)
        _, result = self.compare({"file": "deleted.py"}, "anything")
        self.assertIn("missing", result[0].message)

    def test_crlf_and_utf8_bom(self):
        self.source.write_bytes(b"\xef\xbb\xbffirst = 1  \r\n")
        self.assertEqual((1, []), self.compare({}, "first = 1"))

    def test_cli_json_and_exit_status(self):
        self.compare({"lines": [1, 1]}, "stale")
        cmd = [sys.executable, "-m", "src.sourcetether", "--root", str(self.root), "--json", "--require-snippets"]
        failure = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(1, failure.returncode)
        self.assertEqual("drift", json.loads(failure.stdout)["findings"][0]["code"])
        self.compare({"lines": [1, 1]}, "first = 1")
        success = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(0, success.returncode)
        self.assertEqual({"checked": 1, "findings": []}, json.loads(success.stdout))

    def test_require_snippets_prevents_vacuous_success(self):
        self.doc.write_text("# No examples yet", encoding="utf-8")
        run = subprocess.run([sys.executable, "-m", "src.sourcetether", "--root", str(self.root),
                              "--json", "--require-snippets"], capture_output=True, text=True)
        self.assertEqual(1, run.returncode)
        self.assertEqual("empty", json.loads(run.stdout)["findings"][0]["code"])


if __name__ == "__main__":
    unittest.main()
