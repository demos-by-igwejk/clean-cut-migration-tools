import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from runtime import check_windows_refs


class RunContractTests(unittest.TestCase):
    def test_windows_ref_names_reject_filesystem_collisions(self):
        check_windows_refs(["refs/heads/stable", "refs/heads/dev/next", "refs/migration/BASE"])
        for refs in [
            ["refs/heads/stable", "refs/heads/Stable"],
            ["refs/heads/DEV", "refs/heads/dev/next"],
            ["refs/heads/Release/current", "refs/heads/release/long-term"],
            ["refs/heads/aux"],
            ["refs/heads/CON.txt"],
            ["refs/heads/trailing."],
        ]:
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                check_windows_refs(refs)

    def test_private_directory_and_absolute_path_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp) / "private run"
            command = [sys.executable, SCRIPTS / "runtime.py"]
            created = subprocess.run([*command, "private-dir", private], capture_output=True, text=True)
            self.assertEqual(created.returncode, 0, created.stderr)
            checked = subprocess.run([*command, "check-private-dir", private], capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            marker = private / "keep"
            marker.write_bytes(b"evidence")
            refused = subprocess.run([*command, "private-dir", private], capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0)
            self.assertEqual(marker.read_bytes(), b"evidence")
            for value in ("exceptions.json", str(private / "exceptions.json"),
                          (private / "exceptions.json").as_posix()):
                resolved = subprocess.run([*command, "path", value, private],
                                          capture_output=True, text=True)
                self.assertEqual(resolved.returncode, 0, resolved.stderr)
                self.assertEqual(resolved.stdout.strip(), (private / "exceptions.json").as_posix())
            if os.name == "nt":
                powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
                grant = """
$ErrorActionPreference = 'Stop'
$path = $env:CLEAN_CUT_TEST_DIR
$acl = Get-Acl -LiteralPath $path
$rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
    [System.Security.Principal.SecurityIdentifier]'S-1-1-0', 'Read', 'Allow')
$acl.AddAccessRule($rule)
[System.IO.Directory]::SetAccessControl($path, $acl)
"""
                changed = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", grant],
                                         env={**os.environ, "CLEAN_CUT_TEST_DIR": str(private)},
                                         capture_output=True, text=True)
                self.assertEqual(changed.returncode, 0, changed.stderr)
            else:
                private.chmod(0o755)
            checked = subprocess.run([*command, "check-private-dir", private],
                                     capture_output=True, text=True)
            self.assertNotEqual(checked.returncode, 0)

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
            graph = subprocess.run(["jq", "-ec", "--arg", "layout", "graph", "-f", SCRIPTS / "branch-inputs.jq"],
                                   input=json.dumps({"schema": f"clean-cut-migration-inputs/{version}",
                                                     "branches": data}), text=True, capture_output=True)
            self.assertEqual(json.loads(graph.stdout), {"default": "release/stable", "mappings": [
                {"target": "release/stable", "source_ref": "refs/heads/old"},
                {"target": "next", "source_ref": "refs/heads/next"}]})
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
        self.assertEqual(len(result.stderr.splitlines()), 10)
        inputs.update(source={"host": "github.com", "repository": "octo/old"},
                      operator="Migration Operator", approval_reference="CHG-1234",
                      commit_identity={"name": "Migration Bot", "email": "bot@example.com"},
                      size_acceptance={"metric": "rev-list --disk-usage", "threshold": "<= 500 MiB"})
        inputs["target"].update(host="example.ghe.com", repository="octo/new")
        inputs["branches"] = {"default": "trunk", "mappings": [
            {"target": "release/1", "source_ref": "refs/heads/old"}, {"target": "trunk"}, {"target": "next"}]}
        normalized = subprocess.run(["jq", "-ec", "-f", SCRIPTS / "branch-inputs.jq"],
                                    input=json.dumps(inputs), text=True, capture_output=True)
        self.assertEqual(json.loads(normalized.stdout)["mappings"][1]["source_ref"], "refs/heads/trunk")
        legacy = {**inputs, "schema": "clean-cut-migration-inputs/v1",
                  "branches": {"main": "stable", "maintenance": "integration"}}
        for data in [inputs, legacy, {**inputs, "mode": "production", "rehearsal_evidence_reference": "run-1"}]:
            result = check(data)
            self.assertEqual((result.returncode, result.stdout.strip()), (0, "inputs complete"), result.stderr)
        deferred_size = {**inputs, "size_acceptance": {"metric": "", "threshold": ""}}
        result = check(deferred_size)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "inputs complete"), result.stderr)
        size_check = subprocess.run(
            ["jq", "-er", "-f", SCRIPTS / "check-size-acceptance.jq"],
            input=json.dumps(deferred_size), text=True, capture_output=True)
        self.assertEqual(size_check.returncode, 1)
        self.assertIn("size_acceptance.metric: required before construction", size_check.stderr)
        approved_size = {**deferred_size,
                         "size_acceptance": {"metric": "unique reachable Git object bytes",
                                             "threshold": 500000000}}
        size_check = subprocess.run(
            ["jq", "-er", "-f", SCRIPTS / "check-size-acceptance.jq"],
            input=json.dumps(approved_size), text=True, capture_output=True)
        self.assertEqual((size_check.returncode, size_check.stdout.strip()),
                         (0, "size acceptance complete"), size_check.stderr)
        invalid = [
            ({**inputs, "mode": "production"}, "rehearsal_evidence_reference: required"),
            ({**inputs, "max_push_bytes": "2000000000"}, "max_push_bytes: expected a positive whole number"),
            ({**inputs, "size_acceptance": {"metric": "pack bytes", "threshold": -1}},
             "size_acceptance.threshold: expected a positive whole number of bytes"),
            ({**inputs, "target": {**inputs["target"], "visibility": "secret"}}, "target.visibility: expected one of"),
            ({**inputs, "target": {**inputs["target"], "host": "https://example.ghe.com"}}, "target.host: expected a host"),
            ({**inputs, "target": {**inputs["target"], "host": "GitHub.com", "repository": "Octo/Old"}},
             "target.repository: must not be the source repository"),
            ({**inputs, "signing": {"required": False, "key_reference": "ABC"}}, "signing.key_reference: set signing.required"),
            ({**legacy, "branches": {"main": "stable", "maintenance": "stable"}}, "branches.maintenance: must differ"),
            ({**inputs, "branches": {"default": "dev", "mappings": [{"target": "dev"}, {"target": "dev/next"}]}}, "directory prefix"),
            ({**inputs, "branches": {"default": "-stable", "mappings": [{"target": "-stable"}]}}, "must not start with -"),
            ({**inputs, "branches": {"default": "stable", "mappings": []}}, "at least one"),
            ({**inputs, "branches": {"default": "dev", "mappings": [{"target": "a"}]}}, "selected target"),
            ({**inputs, "branches": {"default": "dev", "mappings": [{"target": "dev"}] * 2}}, "duplicate target"),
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
