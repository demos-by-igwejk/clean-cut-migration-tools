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

    def test_check_inputs_lists_every_missing_or_invalid_field(self):
        template = Path(__file__).resolve().parents[2] / ".github/skills/clean-cut-migration/templates/inputs.json"
        def check(data):
            return subprocess.run(["jq", "-er", "-f", SCRIPTS / "check-inputs.jq"],
                                  input=json.dumps(data), text=True, capture_output=True)
        inputs = json.loads(template.read_text())
        result = check(inputs)
        self.assertEqual(result.returncode, 1)
        self.assertIn("approval_reference: required", result.stderr)
        self.assertEqual(len(result.stderr.splitlines()), 12)
        inputs.update(source={"host": "github.com", "repository": "octo/old"},
                      operator="Migration Operator", approval_reference="CHG-1234",
                      commit_identity={"name": "Migration Bot", "email": "bot@example.com"},
                      size_acceptance={"metric": "rev-list --disk-usage", "threshold": "<= 500 MiB"})
        inputs["target"].update(host="example.ghe.com", repository="octo/new")
        inputs["branches"].update(base="main", development="26A")
        legacy = {**inputs, "schema": "clean-cut-migration-inputs/v1",
                  "branches": {"main": "main", "maintenance": "26A"}}
        for data in [inputs, legacy, {**inputs, "mode": "production", "rehearsal_evidence_reference": "run-1"}]:
            result = check(data)
            self.assertEqual((result.returncode, result.stdout.strip()), (0, "inputs complete"), result.stderr)
        invalid = [
            ({**inputs, "mode": "production"}, "rehearsal_evidence_reference: required"),
            ({**inputs, "max_push_bytes": "2000000000"}, "max_push_bytes: expected a positive whole number"),
            ({**inputs, "target": {**inputs["target"], "visibility": "secret"}}, "target.visibility: expected one of"),
            ({**inputs, "target": {**inputs["target"], "host": "https://example.ghe.com"}}, "target.host: expected a host"),
            ({**inputs, "target": {**inputs["target"], "host": "GitHub.com", "repository": "Octo/Old"}},
             "target.repository: must not be the source repository"),
            ({**inputs, "signing": {"required": False, "key_reference": "ABC"}}, "signing.key_reference: set signing.required"),
            ({**legacy, "branches": {"main": "main", "maintenance": "main"}}, "branches.maintenance: must differ"),
            ({**inputs, "branches": {"base": "dev", "development": "dev/next"}}, "directory prefix"),
            ({**inputs, "branches": {"base": "-stable", "development": "26A"}}, "branches.base: must not start with -"),
            ({**inputs, "operator": "<operator>"}, "operator: replace the placeholder"),
            ({**inputs, "commit_identity": {"name": "Bot <bot>", "email": "bot@example.com"}},
             "commit_identity.name: remove < and >"),
        ]
        for data, problem in invalid:
            result = check(data)
            self.assertEqual(result.returncode, 1, problem)
            self.assertIn(problem, result.stderr)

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
