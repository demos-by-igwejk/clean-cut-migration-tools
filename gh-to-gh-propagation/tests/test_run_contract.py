import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class RunContractTests(unittest.TestCase):
    def test_explicit_v2_and_existing_v1_resolve_to_the_same_mapping(self):
        branches = {"base": "release/stable", "development": "next", "source_base_ref": "refs/heads/old"}
        legacy = {"main": "release/stable", "maintenance": "next", "source_main_ref": "refs/heads/old"}
        def read(version, data):
            return subprocess.run(["jq", "-ec", "-f", SCRIPTS / "branch-inputs.jq"],
                                  input=json.dumps({"schema": f"clean-cut-migration-inputs/{version}",
                                                    "branches": data}), text=True, capture_output=True)
        expected = {**branches, "source_development_ref": "refs/heads/next"}
        for version, data in [("v1", legacy), ("v2", branches)]:
            result = read(version, data)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), expected)
        for data in [{}, {**branches, "development": ""}, {**branches, "source_base_ref": "HEAD"}]:
            self.assertNotEqual(read("v2", data).returncode, 0)

    def test_journal_preserves_attempts_across_operator_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            def event(actor, attempt, kind, *extra):
                return subprocess.run([sys.executable, SCRIPTS / "journal.py", "--run-dir", tmp,
                                       "--phase", "publication", "--actor", actor, "--attempt", str(attempt),
                                       "--event", kind, "--action", "Check target policy", *extra],
                                      text=True, capture_output=True)
            path = Path(tmp) / "journal.jsonl"
            for kind in ("intent", "blocked", "decision", "handoff"):
                result = event("operator-a", 1, kind, "--reference", "reports/rules-1")
                self.assertEqual(result.returncode, 0, result.stderr)
            previous = path.read_bytes()
            invalid = event("operator-b", 2, "resume")
            self.assertNotEqual(invalid.returncode, 0)
            self.assertEqual(path.read_bytes(), previous)
            for kind in ("resume", "intent", "pass"):
                result = event("operator-b", 2, kind, "--reference", "reports/rules-2")
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(path.read_bytes().startswith(previous))
            entries = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual([(e["actor"], e["attempt"]) for e in entries],
                             [("operator-a", 1)] * 4 + [("operator-b", 2)] * 3)
            path.unlink()
            path.mkdir()
            failed = event("operator-b", 3, "intent")
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("Cannot append journal event", failed.stderr)
