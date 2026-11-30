"""Regression tests for gh-to-gh-propagation/scripts.

Run: python3 -m unittest discover -s gh-to-gh-propagation/tests -v
Requires git and jq; LFS tests are skipped when git-lfs is absent. Scripts run under
/bin/bash on Unix and Git Bash on Windows. GitHub API calls go to
mock_gh.py; nothing contacts a real GitHub host.
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
BASH = os.environ.get("MIGRATION_BASH") or (
    "/bin/bash" if os.name != "nt" and Path("/bin/bash").exists() else shutil.which("bash"))
if os.name == "nt" and BASH:
    # Git for Windows' launcher prepends real Git ahead of the fixture shims.
    BASH = subprocess.run([BASH, "-c", 'cygpath -w "$BASH"'], check=True,
                          capture_output=True, encoding="utf-8").stdout.strip()
REAL_GIT = shutil.which("git")
LEGACY_BRANCHES = ("--main-branch", "stable", "--maint-branch", "integration")
HAS_LFS = subprocess.run(["git", "lfs", "version"], capture_output=True).returncode == 0
BASE_ENV = {
    **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Fixture",
    "GIT_COMMITTER_NAME": "Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
    "GIT_TERMINAL_PROMPT": "0",
    "MIGRATION_PYTHON": sys.executable,
}
MANUAL = ["secret_values", "environment_protection_and_tag_policies",
          "branch_protection_and_rulesets", "permissions_and_teams",
          "webhooks_apps_and_deploy_keys", "workflows_and_runners",
          "lfs_security_and_metadata", "oidc_and_cloud_trust",
          "dependabot_and_codespaces_secrets", "organization_secret_and_variable_access"]
EVIDENCE = {"status": "verified", "owner": "owner", "evidence": "fixture evidence",
            "reference": "MIG-1", "date": "2026-01-02"}


def run(args, env=None, input=None, check=True):
    result = subprocess.run([str(a) for a in args],
                            input=input.encode("utf-8") if input is not None else None,
                            capture_output=True, env=env or BASE_ENV)
    result.stdout = result.stdout.decode("utf-8").replace("\r\n", "\n")
    result.stderr = result.stderr.decode("utf-8").replace("\r\n", "\n")
    if check and result.returncode:
        raise AssertionError(f"{args} -> {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result


def script(name, *args, env=None, input=None):
    return run([BASH, (SCRIPTS / name).as_posix(), *args], env=env, input=input, check=False)


def remove_tree(path):
    def retry_readonly(function, name, exc):
        if not isinstance(exc[1], PermissionError):
            raise exc[1]
        os.chmod(name, stat.S_IWRITE | stat.S_IREAD)
        function(name)
    if path.exists():
        shutil.rmtree(path, onerror=retry_readonly)


def lfs_pointer(content):
    oid = hashlib.sha256(content.encode()).hexdigest()
    return oid, (f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\n"
                 f"size {len(content.encode())}\n")


def store_lfs(git_dir, content):
    oid = hashlib.sha256(content.encode()).hexdigest()
    path = Path(git_dir) / "lfs" / "objects" / oid[:2] / oid[2:4] / oid
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))
    return path


class Repo:
    def __init__(self, path):
        self.path = Path(path)
        run(["git", "init", "-q", "--bare", "-b", "stable", self.path])

    def git(self, *args, input=None, check=True):
        return run(["git", f"--git-dir={self.path}", *args], input=input,
                   check=check).stdout.strip()

    def tree(self, files):
        entries, dirs = [], {}
        for path, value in files.items():
            head, _, tail = path.partition("/")
            if tail:
                dirs.setdefault(head, {})[tail] = value
            elif isinstance(value, tuple):
                entries.append(f"160000 commit {value[1]}\t{head}")
            else:
                blob = self.git("hash-object", "-w", "--stdin", input=value)
                entries.append(f"100644 blob {blob}\t{head}")
        for name, sub in dirs.items():
            entries.append(f"040000 tree {self.tree(sub)}\t{name}")
        return self.git("mktree", input="".join(e + "\n" for e in entries))

    def commit(self, files, message, *parents):
        args = [part for p in parents for part in ("-p", p)]
        return self.git("commit-tree", self.tree(files), "-m", message, *args)

    def ref(self, name, oid):
        self.git("update-ref", name, oid)

    def rev(self, name):
        return self.git("rev-parse", name)

    def refs(self):
        out = self.git("for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in out.splitlines() if line)


def source_repo(root, relation="diverged", stable_files=None, integration_files=None, base_files=None):
    src = Repo(Path(root) / "source.git")
    old = src.commit({"README.md": "v0\n", "history-only.bin": "H" * 4096}, "old history")
    base_files = base_files or {"README.md": "base\n", "shared.txt": "shared\n"}
    base = src.commit(base_files, "base", old)
    stable_files = stable_files or {**base_files, "stable.txt": "stable\n"}
    integration_files = integration_files or {**base_files, "integration.txt": "integration\n"}
    if relation == "equal":
        stable = integration = base
    elif relation == "main-ancestor":
        stable, integration = base, src.commit(integration_files, "integration work", base)
    elif relation == "maint-ancestor":
        stable, integration = src.commit(stable_files, "stable work", base), base
    elif relation == "diverged":
        stable = src.commit(stable_files, "stable work", base)
        integration = src.commit(integration_files, "integration work", base)
    elif relation == "criss-cross":
        a = src.commit({"a": "1\n"}, "a", base)
        b = src.commit({"b": "1\n"}, "b", base)
        stable = src.commit({"a": "2\n", "b": "1\n"}, "merge b", a, b)
        integration = src.commit({"a": "1\n", "b": "2\n"}, "merge a", b, a)
    elif relation == "no-merge-base":
        stable = src.commit(stable_files, "stable work", base)
        integration = src.commit(integration_files, "unrelated root")
    src.ref("refs/heads/stable", stable)
    src.ref("refs/heads/integration", integration)
    return src


class GitTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lean-tests-"))
        self.addCleanup(remove_tree, self.tmp)

    def build(self, src, manifest=None, *extra, stable=None, integration=None, branches=LEGACY_BRANCHES):
        manifest = manifest or self.tmp / "manifest.json"
        return script("build-baseline.sh", "build", "--git-dir", src.path,
                      "--main-commit", stable or src.rev("refs/heads/stable"),
                      "--maint-commit", integration or src.rev("refs/heads/integration"),
                      "--approval", "CHG-1", "--operator", "tester",
                      "--manifest", manifest, *branches, *extra)

    def publish(self, src, target, *extra, manifest=None, env=None, target_url=None, source_url=None):
        return script("publish-baseline.sh", "--manifest", manifest or self.tmp / "manifest.json",
                      "--git-dir", src.path, "--source-url", source_url or src.path,
                      "--target-url", target_url or target.path.as_uri(), *extra, env=env)

    def mock_git(self, state, env=None):
        state.setdefault("target_url", (self.tmp / "target.git").as_uri())
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        wrapper = bin_dir / "git"
        wrapper.write_bytes(
            f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{(HERE / "mock_git.py").as_posix()}" "$@"\n'
            .encode("utf-8"))
        wrapper.chmod(0o755)
        self.git_state_file = self.tmp / "git-state.json"
        self.git_log_file = self.tmp / "git-log.jsonl"
        self.git_state_file.write_text(json.dumps(state))
        self.git_log_file.write_text("")
        env = env or BASE_ENV
        return {**env, "PATH": f"{bin_dir}{os.pathsep}{env['PATH']}", "REAL_GIT": REAL_GIT,
                "MOCK_GIT_STATE": str(self.git_state_file), "MOCK_GIT_LOG": str(self.git_log_file)}

    def git_pushes(self):
        return [args for line in self.git_log_file.read_text().splitlines()
                if "push" in (args := json.loads(line))]

    def mirror(self, target):
        path = self.tmp / f"mirror-{len(list(self.tmp.glob('mirror-*')))}.git"
        run(["git", "clone", "-q", "--mirror", target.path.as_uri(), path])
        return path

    def published(self, relation="diverged", **files):
        src = source_repo(self.tmp, relation, **files)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        result = self.publish(src, target, "--no-api-checks", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        return src, target

    def verify(self, mirror, *extra, env=None):
        return script("verify-lean-repo.sh", "--manifest", self.tmp / "manifest.json",
                      "--repo", mirror, *extra, env=env)

    def source_commits(self, src):
        path = self.tmp / "source-commits.txt"
        path.write_bytes((src.git("rev-list", "--exclude=refs/migration/*", "--all") + "\n").encode("utf-8"))
        return path


class RankBlobsTests(GitTestCase):
    def test_paths_with_spaces_and_limit(self):
        repo = Repo(self.tmp / "r.git")
        repo.ref("refs/heads/stable", repo.commit(
            {"dir with space/a b.txt": "A" * 300, " lead.txt": "L" * 200, "small": "s"}, "c"))
        result = script("rank-blobs.sh", "--git-dir", repo.path, "--limit", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [line.split("\t") for line in result.stdout.splitlines()]
        self.assertEqual([(r[0], r[2]) for r in rows],
                         [("300", "dir with space/a b.txt"), ("200", " lead.txt")])

    def test_selected_object_size_excludes_old_commit_ancestry(self):
        src = source_repo(self.tmp)
        stable = src.rev("refs/heads/stable")
        development = src.rev("refs/heads/integration")
        merge_base = src.git("merge-base", stable, development)
        whole_history = int(src.git("rev-list", "--objects", "--all", "--disk-usage"))
        selected_trees = int(src.git("rev-list", "--objects", "--disk-usage", "--no-walk",
                                     stable, development, merge_base))
        self.assertGreater(selected_trees, 0)
        self.assertLess(selected_trees, whole_history)


class BuildBaselineTests(GitTestCase):
    @unittest.skipUnless(os.name == "nt", "Windows filesystem constraint")
    def test_windows_ref_collisions_fail_before_construction(self):
        src = source_repo(self.tmp)
        for base, development in [("stable", "Stable"), ("aux", "dev"), ("Dev", "dev/next")]:
            with self.subTest(base=base, development=development):
                result = self.build(src, branches=(
                    "--base-branch", base, "--development-branch", development,
                    "--main-ref", "refs/heads/stable", "--maint-ref", "refs/heads/integration"))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Windows", result.stderr)
                self.assertFalse(any(ref.startswith("refs/migration/") for ref in src.refs()))

    def inspect(self, src):
        result = script("build-baseline.sh", "inspect", "--git-dir", src.path, *LEGACY_BRANCHES)
        values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        return result, values

    def test_relations(self):
        for relation, code, count in [("equal", 0, 1), ("main-ancestor", 0, 2),
                                      ("maint-ancestor", 0, 2), ("diverged", 0, 3),
                                      ("criss-cross", 1, None), ("no-merge-base", 1, None)]:
            with self.subTest(relation=relation):
                remove_tree(self.tmp / "source.git")
                (self.tmp / "manifest.json").unlink(missing_ok=True)
                src = source_repo(self.tmp, relation)
                result, values = self.inspect(src)
                self.assertEqual(result.returncode, code, result.stderr)
                expected = {"criss-cross": "multiple-merge-bases"}.get(relation, relation)
                self.assertEqual(values["RELATION"], expected)
                built = self.build(src)
                self.assertEqual(built.returncode, code, built.stderr)
                if code:
                    self.assertFalse(any(r.startswith("refs/migration/") for r in src.refs()))
                    continue
                manifest = json.loads((self.tmp / "manifest.json").read_text())
                self.assertEqual(manifest["baseline"]["commit_count"], count)
                stable, integration = (manifest["target_refs"][r] for r in ("refs/heads/stable", "refs/heads/integration"))
                self.assertEqual(src.rev(stable + "^{tree}"), src.rev("refs/heads/stable^{tree}"))
                self.assertEqual(src.rev(integration + "^{tree}"), src.rev("refs/heads/integration^{tree}"))
                self.assertEqual(int(src.git("rev-list", "--count", stable, integration)), count)
                self.assertIn("Source-Commit: " + src.rev("refs/heads/stable"),
                              src.git("show", "-s", "--format=%B", stable))

    def test_explicit_nonconflicting_names_required_before_construction(self):
        src = source_repo(self.tmp)
        for command in ("inspect", "build"):
            for args in [(), ("--base-branch", "trunk"), (*LEGACY_BRANCHES, "--base-branch", "trunk"),
                         ("--base-branch", "a", "--development-branch", "a/b"),
                         ("--base-branch", "a", "--development-branch", "a"),
                         ("--base-branch", "", "--development-branch", "a")]:
                with self.subTest(command=command, args=args):
                    result = script("build-baseline.sh", command, "--git-dir", src.path, *args)
                    self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(any(r.startswith("refs/migration/") for r in src.refs()))

    def test_drift_shallow_and_no_clobber(self):
        src = source_repo(self.tmp)
        drift = self.build(src, None, stable=src.rev("refs/heads/integration"))
        self.assertEqual(drift.returncode, 1)
        self.assertIn("drift", drift.stderr)
        self.assertEqual(self.build(src).returncode, 0)
        manifest = (self.tmp / "manifest.json").read_text()
        again = self.build(src, self.tmp / "other.json")
        self.assertEqual(again.returncode, 1)
        self.assertFalse((self.tmp / "other.json").exists())
        self.assertEqual(self.build(src).returncode, 1)
        self.assertEqual((self.tmp / "manifest.json").read_text(), manifest)
        shallow = self.tmp / "shallow.git"
        run(["git", "clone", "-q", "--bare", "--depth", "1", src.path.as_uri(), shallow])
        result = script("build-baseline.sh", "inspect", "--git-dir", shallow, *LEGACY_BRANCHES)
        self.assertEqual(result.returncode, 1)
        self.assertIn("shallow", result.stderr)

    def test_replacement_refs_do_not_change_tree(self):
        src = source_repo(self.tmp)
        stable = src.rev("refs/heads/stable")
        fake = src.commit({"replaced.txt": "replacement\n"}, "replacement")
        src.git("replace", stable, fake)
        self.assertEqual(self.build(src).returncode, 0)
        manifest = json.loads((self.tmp / "manifest.json").read_text())
        self.assertEqual(manifest["baseline"]["main"]["tree"],
                         run(["git", f"--git-dir={src.path}", "--no-replace-objects",
                              "rev-parse", stable + "^{tree}"]).stdout.strip())

    def test_tree_override_is_recorded(self):
        src = source_repo(self.tmp)
        cleaned = src.tree({"README.md": "base\n"})
        result = self.build(src, None, "--base-tree", cleaned)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((self.tmp / "manifest.json").read_text())
        self.assertEqual(manifest["baseline"]["base"]["tree"], cleaned)
        self.assertTrue(manifest["baseline"]["base"]["tree_override"])
        self.assertNotEqual(manifest["source"]["merge_base"]["tree"], cleaned)

    @unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen not available")
    def test_ssh_signing(self):
        src = source_repo(self.tmp)
        key = self.tmp / "key"
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key])
        src.git("config", "gpg.format", "ssh")
        result = self.build(src, None, "--signing-key", key)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((self.tmp / "manifest.json").read_text())
        self.assertTrue(manifest["signed"])
        signers = self.tmp / "allowed"
        signers.write_bytes(("fixture@example.invalid " + (self.tmp / "key.pub").read_text()).encode("utf-8"))
        src.git("-c", f"gpg.ssh.allowedSignersFile={signers}", "verify-commit",
                manifest["target_refs"]["refs/heads/stable"])


class PublishTests(GitTestCase):
    def test_listing_failures_never_look_empty(self):
        src = source_repo(self.tmp)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        for fail_listing in (1, 2):
            with self.subTest(fail_listing=fail_listing):
                env = self.mock_git({"fail_listing": fail_listing})
                result = self.publish(src, target, "--no-api-checks", "--apply", env=env)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("target refs", result.stderr)
                self.assertEqual(self.git_pushes(), [])
                self.assertEqual(target.refs(), {})

    def test_post_push_listing_failure_reports_unverified_publication(self):
        src = source_repo(self.tmp)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        env = self.mock_git({"fail_listing": 3})
        result = self.publish(src, target, "--no-api-checks", "--apply", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot verify target refs after push", result.stderr)
        self.assertNotIn("Published exactly", result.stdout)
        self.assertEqual(len(self.git_pushes()), 1)
        self.assertEqual(len(target.refs()), 2)

    def test_empty_ref_leases_preserve_a_branch_created_after_recheck(self):
        src = source_repo(self.tmp)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        base = json.loads((self.tmp / "manifest.json").read_text())["baseline"]["base"]["commit"]
        env = self.mock_git({"before_push": {"source": str(src.path), "target": str(target.path),
                                            "oid": base}})
        result = self.publish(src, target, "--no-api-checks", "--apply", env=env)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(target.refs(), {"refs/heads/stable": base})

    def test_dry_run_then_atomic_apply(self):
        src = source_repo(self.tmp)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        dry = self.publish(src, target, "--no-api-checks", target_url=str(target.path))
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("DRY RUN", dry.stdout)
        self.assertEqual(target.refs(), {})
        applied = self.publish(src, target, "--no-api-checks", "--apply", target_url=str(target.path))
        self.assertEqual(applied.returncode, 0, applied.stderr)
        manifest = json.loads((self.tmp / "manifest.json").read_text())
        self.assertEqual(target.refs(), manifest["target_refs"])
        again = self.publish(src, target, "--no-api-checks", "--apply", target_url=str(target.path))
        self.assertEqual(again.returncode, 1)
        self.assertIn("not empty", again.stderr)

    def test_rejected_branch_publishes_nothing(self):
        src = source_repo(self.tmp)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        hook = target.path / "hooks" / "update"
        hook.write_bytes(b'#!/bin/sh\n[ "$1" = "refs/heads/integration" ] && exit 1\nexit 0\n')
        hook.chmod(0o755)
        result = self.publish(src, target, "--no-api-checks", "--apply")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(target.refs(), {})

    def test_preflight_stops(self):
        src = source_repo(self.tmp)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        small = self.publish(src, target, "--no-api-checks", "--max-push-bytes", "10")
        self.assertEqual(small.returncode, 1)
        self.assertIn("estimated pack", small.stderr)
        src.ref("refs/heads/stable", src.commit({"new": "x\n"}, "drift", src.rev("refs/heads/stable")))
        drift = self.publish(src, target, "--no-api-checks")
        self.assertEqual(drift.returncode, 1)
        self.assertIn("source drift", drift.stderr)
        self.assertEqual(target.refs(), {})

    def test_lfsconfig_endpoint_requires_review(self):
        files = {"README.md": "base\n", ".lfsconfig": "[lfs]\n\turl = https://archive.example/lfs\n"}
        src = source_repo(self.tmp, "equal", base_files=files)
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        result = self.publish(src, target, "--no-api-checks")
        self.assertEqual(result.returncode, 1)
        self.assertIn("lfs.url", result.stderr)
        self.assertEqual(self.publish(src, target, "--no-api-checks",
                                      "--lfsconfig-reviewed").returncode, 0)


class MockGhMixin:
    def mock_env(self, state):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        gh = bin_dir / "gh"
        gh.write_bytes(
            f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{(HERE / "mock_gh.py").as_posix()}" "$@"\n'
            .encode("utf-8"))
        gh.chmod(0o755)
        self.state_file = self.tmp / "gh-state.json"
        self.log_file = self.tmp / "gh-log.jsonl"
        self.state_file.write_text(json.dumps(state))
        self.log_file.write_text("")
        return {**BASE_ENV, "PATH": f"{bin_dir}{os.pathsep}{BASE_ENV['PATH']}",
                "MOCK_GH_STATE": str(self.state_file), "MOCK_GH_LOG": str(self.log_file)}

    def calls(self):
        return [json.loads(l) for l in self.log_file.read_text().splitlines() if '"route"' in l]

    def writes(self):
        return [c for c in self.calls() if c["method"] != "GET"]

    def state(self):
        return json.loads(self.state_file.read_text())


def repo_record(host, name, **overrides):
    record = {
        "repo": {"html_url": f"https://{host}/{name}", "full_name": name, "archived": False,
                 "clone_url": f"https://{host}/{name}.git",
                 "ssh_url": f"git@{host}:{name}.git",
                 "visibility": "private", "default_branch": "stable", "description": "fixture",
                 "homepage": "", "has_issues": True, "has_projects": False, "has_wiki": False,
                 "has_discussions": False, "allow_merge_commit": True, "allow_squash_merge": True,
                 "allow_rebase_merge": False, "allow_auto_merge": False,
                 "delete_branch_on_merge": True, "allow_update_branch": False,
                 "web_commit_signoff_required": False, "squash_merge_commit_title": "PR_TITLE",
                 "squash_merge_commit_message": "PR_BODY", "merge_commit_title": "PR_TITLE",
                 "merge_commit_message": "PR_BODY"},
        "topics": ["fixture"], "variables": [], "secrets": [], "org_variables": [],
        "org_secrets": [], "actions_enabled": False, "hooks": [], "rulesets": [],
        "environments": {},
    }
    record.update(overrides)
    return record


def environment(timer=0, policy=None, **extra):
    rules = [{"type": "wait_timer", "wait_timer": timer}] if timer else []
    if policy:
        rules.append({"type": "branch_policy"})
    return {"protection_rules": rules, "deployment_branch_policy": policy, **extra}


def two_hosts(source=None, target=None):
    return {"hosts": {
        "src.example": {"repos": {"org/source": source or repo_record("src.example", "org/source")}},
        "tgt.example": {"repos": {"org/target": target or repo_record("tgt.example", "org/target")}},
    }}


class BranchGraphTests(GitTestCase, MockGhMixin):
    def inspect_graph(self, src, names, default):
        selection = self.tmp / "selected branches.json"
        selection.write_text(json.dumps({"default": default, "mappings": [
            {"target": t, "source_ref": "refs/heads/" + s} for t, s in names]}))
        self.args = ("--git-dir", src.path, "--branches-file", selection)
        result = script("build-baseline.sh", "inspect", *self.args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def build_graph(self, plan, *extra, manifest=None):
        path = self.tmp / "approved plan.json"
        path.write_text(json.dumps(plan))
        return script("build-baseline.sh", "build", *self.args, "--approved-plan", path,
                      "--approval", "CHG-graph", "--operator", "tester",
                      "--manifest", manifest or self.tmp / "manifest.json", *extra)

    def test_one_branch_approved_tree_and_frozen_source(self):
        src = source_repo(self.tmp)
        plan = self.inspect_graph(src, [("release/long-term", "integration")], "release/long-term")
        tip = src.rev("refs/heads/integration")
        self.assertEqual(set(plan["nodes"]), {tip})
        self.assertEqual(plan["nodes"][tip]["parents"], [])
        cleaned = src.tree({"README": "approved\n"})
        plan["nodes"][tip]["tree"] = cleaned
        src.ref("refs/heads/integration", src.rev("refs/heads/stable"))
        failed = self.build_graph(plan)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("drift", failed.stderr)
        self.assertFalse((self.tmp / "manifest.json").exists())
        src.ref("refs/heads/integration", tip)
        built = self.build_graph(plan)
        self.assertEqual(built.returncode, 0, built.stderr)
        target = Repo(self.tmp / "target.git")
        result = self.publish(src, target, "--no-api-checks", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.rev("release/long-term^{tree}"), cleaned)
        result = self.verify(self.mirror(target), "--source-commits", self.source_commits(src))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_criss_cross_separate_root_and_bridging_merge_end_to_end(self):
        src = source_repo(self.tmp, relation="criss-cross")
        a, b = src.rev("stable^1"), src.rev("stable^2")
        first, second, base = src.rev("stable"), src.rev("integration"), src.rev("stable^1^1")
        orphan = src.commit({"unrelated": "standalone\n"}, "independent")
        bridge = src.commit({"join": "approved source merge\n"}, "bridge", first, orphan)
        src.ref("refs/heads/orphan", orphan)
        src.ref("refs/heads/bridge", bridge)
        names = [("stable", "stable"), ("support/stable", "stable"), ("integration", "integration"),
                 ("delivery/combined", "bridge"), ("docs/handbook", "orphan")]
        plan = self.inspect_graph(src, names, "docs/handbook")
        expected = {base: [], orphan: [], a: [base], b: [base],
                    first: sorted([a, b]), second: sorted([a, b]), bridge: sorted([first, orphan])}
        self.assertEqual({k: n["parents"] for k, n in plan["nodes"].items()}, expected)
        # A fabricated common root must be rejected even when every approved tip matches.
        plan["nodes"][orphan]["parents"] = [base]
        self.assertNotEqual(self.build_graph(plan).returncode, 0)
        self.assertFalse(any(r.startswith("refs/migration/") for r in src.refs()))
        plan["nodes"][orphan]["parents"] = []
        built = self.build_graph(plan)
        self.assertEqual(built.returncode, 0, built.stderr)
        manifest_path = self.tmp / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        self.assertEqual(manifest["default_branch"], "docs/handbook")
        nodes = manifest["nodes"]
        refs = manifest["target_refs"]
        self.assertEqual(refs["refs/heads/stable"], refs["refs/heads/support/stable"])
        self.assertEqual(set(src.git("merge-base", "--all", nodes[first]["commit"], nodes[second]["commit"]).splitlines()),
                         {nodes[a]["commit"], nodes[b]["commit"]})
        unrelated = run(["git", f"--git-dir={src.path}", "merge-base", "--all",
                         nodes[orphan]["commit"], nodes[first]["commit"]], check=False)
        self.assertEqual((unrelated.returncode, unrelated.stdout), (1, ""))
        target = Repo(self.tmp / "target.git")
        # A live source can drift independently of the frozen construction mirror.
        live = Repo(self.tmp / "live.git")
        src.git("push", "-q", live.path.as_uri(), "refs/heads/*:refs/heads/*")
        live.ref("refs/heads/orphan", first)
        drift = self.publish(src, target, "--no-api-checks", "--apply", source_url=live.path.as_uri())
        self.assertNotEqual(drift.returncode, 0)
        self.assertIn("source drift: refs/heads/orphan", drift.stderr)
        self.assertEqual(target.refs(), {})
        # One denied ref rejects the *whole* atomic transaction, even for an unrelated root.
        hook = target.path / "hooks" / "update"
        hook.write_bytes(b'#!/bin/sh\n[ "$1" != "refs/heads/docs/handbook" ]\n')
        hook.chmod(0o755)
        result = self.publish(src, target, "--no-api-checks", "--apply")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(target.refs(), {})
        hook.unlink()
        url = "https://tgt.example/org/lean.git"
        record = repo_record("tgt.example", "org/lean", branch_rules={"docs/handbook": [{"type": "pull_request"}]})
        env = self.mock_env({"hosts": {"tgt.example": {"repos": {"org/lean": record}}}})
        env = self.mock_git({"transports": {url: target.path.as_uri()}}, env)
        result = self.publish(src, target, "--target-host", "tgt.example", "--target-repo",
                              "org/lean", "--apply", env=env, target_url=url)
        self.assertIn("active branch rules", result.stderr)
        self.assertEqual(target.refs(), {})
        result = self.publish(src, target, "--target-host", "tgt.example", "--target-repo",
                              "org/lean", "--rules-reviewed", "--apply", env=env, target_url=url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.refs(), refs)
        mirror, source_commits = self.mirror(target), self.source_commits(src)
        result = self.verify(mirror, "--source-commits", source_commits)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        nodes[bridge]["parents"] = [first]
        manifest_path.write_text(json.dumps(manifest))
        result = self.verify(mirror, "--source-commits", source_commits)
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL   graph", result.stdout)

    def test_new_mapping_rejects_all_name_collisions(self):
        src = source_repo(self.tmp)
        mappings = self.tmp / "mappings.json"
        pairs = [("a", "a"), ("a", "a/b"), ("a", "bad..ref")]
        if os.name == "nt":
            pairs += [("ok", "NUL"), ("dev", "Dev/next"), ("dev", "DEV")]
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                mappings.write_text(json.dumps({"default": a, "mappings": [
                    {"target": t, "source_ref": "refs/heads/stable"} for t in (a, b)]}))
                result = script("build-baseline.sh", "inspect", "--git-dir", src.path, "--branches-file", mappings)
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(result.stderr)

    def test_missing_source_parent_is_an_error_not_an_independent_root(self):
        src = source_repo(self.tmp)
        base = src.rev("stable^1")
        missing = src.path / "objects" / base[:2] / base[2:]
        missing.chmod(stat.S_IREAD | stat.S_IWRITE)
        missing.unlink()
        mapping = self.tmp / "mapping.json"
        mapping.write_text(json.dumps({"default": "stable", "mappings": [{"target": "stable"}, {"target": "integration"}]}))
        result = script("build-baseline.sh", "inspect", "--git-dir", src.path, "--branches-file", mapping)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "")

    @unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen not available")
    def test_graph_signs_interior_snapshots_and_creates_refs_only_once(self):
        src = source_repo(self.tmp)
        plan = self.inspect_graph(src, [("stable", "stable"), ("integration", "integration")], "integration")
        key = self.tmp / "key"
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key])
        src.git("config", "gpg.format", "ssh")
        signers = self.tmp / "allowed"
        signers.write_bytes(("fixture@example.invalid " + (self.tmp / "key.pub").read_text()).encode())
        built = self.build_graph(plan, "--signing-key", key)
        self.assertEqual(built.returncode, 0, built.stderr)
        path = self.tmp / "manifest.json"
        original = path.read_bytes()
        manifest = json.loads(original)
        self.assertTrue(manifest["signed"])
        for node in manifest["nodes"].values():
            src.git("-c", f"gpg.ssh.allowedSignersFile={signers}", "verify-commit", node["commit"])
        refs = src.refs()
        self.assertNotEqual(self.build_graph(plan).returncode, 0)
        self.assertEqual(path.read_bytes(), original)
        retry = self.tmp / "other.json"
        self.assertNotEqual(self.build_graph(plan, manifest=retry).returncode, 0)
        self.assertFalse(retry.exists())
        self.assertEqual(src.refs(), refs)

    @unittest.skipUnless(HAS_LFS, "git-lfs not installed")
    def test_lfs_only_in_one_of_several_merge_bases(self):
        src = source_repo(self.tmp, relation="criss-cross")
        plan = self.inspect_graph(src, [("stable", "stable"), ("integration", "integration")], "integration")
        content = "payload retained only by one best merge base\n"
        oid, pointer = lfs_pointer(content)
        tree = src.tree({".gitattributes": "*.bin filter=lfs diff=lfs merge=lfs -text\n", "a.bin": pointer})
        plan["nodes"][src.rev("stable^2")]["tree"] = tree
        store_lfs(src.path, content)
        built = self.build_graph(plan)
        self.assertEqual(built.returncode, 0, built.stderr)
        target = Repo(self.tmp / "target.git")
        refused = self.publish(src, target, "--no-api-checks", "--lfs", "no", "--apply")
        self.assertIn("LFS attributes found", refused.stderr)
        self.assertFalse(target.refs())
        applied = self.publish(src, target, "--no-api-checks", "--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        payload = target.path / "lfs" / "objects" / oid[:2] / oid[2:4] / oid
        self.assertEqual(payload.read_bytes(), content.encode())
        payload.unlink()
        result = self.verify(self.mirror(target), "--source-commits", self.source_commits(src),
                             "--lfs-url", target.path.as_uri())
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL   lfs-fsck.", result.stdout)


class PublishApiTests(GitTestCase, MockGhMixin):
    def test_mapped_branch_rule_block_then_review_publish_and_verify(self):
        src = source_repo(self.tmp)
        args = ("--base-branch", "BASE", "--development-branch", "dev/next",
                "--main-ref", "refs/heads/stable", "--maint-ref", "refs/heads/integration")
        result = script("build-baseline.sh", "inspect", "--git-dir", src.path, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        built = self.build(src, branches=args)
        self.assertEqual(built.returncode, 0, built.stderr)
        target = Repo(self.tmp / "target.git")
        url = "https://tgt.example/org/lean.git"
        record = repo_record("tgt.example", "org/lean", branch_rules={"dev/next": [{"type": "pull_request"}]})
        env = self.mock_env({"hosts": {"tgt.example": {"repos": {"org/lean": record}}}})
        env = self.mock_git({"transports": {url: target.path.as_uri()}}, env)
        def publish(*flags):
            return self.publish(src, target, "--target-host", "tgt.example", "--target-repo",
                                "org/lean", *flags, env=env, target_url=url)
        blocked = publish("--apply")
        self.assertEqual(blocked.returncode, 1, blocked.stderr)
        self.assertIn("active branch rules", blocked.stderr)
        self.assertFalse(target.refs())
        self.assertTrue(any(c.get("route", "").endswith("dev%2Fnext") for c in self.calls()))
        reviewed = publish("--rules-reviewed")
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        applied = publish("--rules-reviewed", "--apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(set(target.refs()), {"refs/heads/BASE", "refs/heads/dev/next"})
        result = self.verify(self.mirror(target), "--source-commits", self.source_commits(src))
        self.assertEqual(result.returncode, 0, result.stdout)

    def run_checks(self, target_record, *extra, target_url="https://tgt.example/org/lean.git",
                   git_config=None):
        src = source_repo(self.tmp)
        if not (self.tmp / "manifest.json").exists():
            self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        for key, value in (git_config or {}).items():
            src.git("config", key, value)
        host = target_record["repo"]["html_url"].split("/")[2]
        env = self.mock_env({"hosts": {host: {"repos": {"org/lean": target_record}}}})
        env = self.mock_git({"transports": {target_url: target.path.as_uri()}}, env)
        return self.publish(src, target, "--target-host", host,
                            "--target-repo", "org/lean", *extra, env=env, target_url=target_url)

    def test_api_checks_are_bound_to_actual_push_destination(self):
        for url in ("https://other.example/org/lean.git", "https://tgt.example/org/other.git"):
            with self.subTest(url=url):
                result = self.run_checks(repo_record("tgt.example", "org/lean"), "--apply",
                                         target_url=url)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("does not match the API-checked repository", result.stderr)
                self.assertEqual(self.git_pushes(), [])
                self.assertEqual(Repo(self.tmp / "target.git").refs(), {})
                remove_tree(self.tmp / "target.git")

    def test_rewritten_push_destination_is_rejected(self):
        for setting in ("insteadOf", "pushInsteadOf"):
            with self.subTest(setting=setting):
                key = f"url.https://elsewhere.example/.{setting}"
                result = self.run_checks(repo_record("tgt.example", "org/lean"), "--apply",
                                         git_config={key: "https://tgt.example/"})
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("Git URL rewrite affects the target", result.stderr)
                self.assertEqual(self.git_pushes(), [])
                run(["git", f"--git-dir={self.tmp / 'source.git'}", "config", "--unset", key])
                remove_tree(self.tmp / "target.git")

    def test_canonical_https_and_ghe_ssh_destinations_can_publish(self):
        for url in ("https://tgt.example/org/lean.git", "target-sub@target-sub.ghe.com:org/lean.git",
                    "ssh://target-sub@target-sub.ghe.com/org/lean.git"):
            with self.subTest(url=url):
                record = repo_record("tgt.example", "org/lean")
                if "target-sub" in url:
                    record = repo_record("target-sub.ghe.com", "org/lean")
                    record["repo"]["ssh_url"] = "target-sub@target-sub.ghe.com:org/lean.git"
                result = self.run_checks(record, "--apply", target_url=url)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(len(self.git_pushes()), 1)
                self.assertEqual(len(Repo(self.tmp / "target.git").refs()), 2)
                remove_tree(self.tmp / "target.git")

    def test_no_api_checks_cannot_publish_to_hosted_target(self):
        result = self.run_checks(repo_record("tgt.example", "org/lean"), "--no-api-checks", "--apply")
        self.assertEqual(result.returncode, 1)
        self.assertIn("only permits local", result.stderr)
        self.assertEqual(self.git_pushes(), [])

    def test_api_gates(self):
        enabled = self.run_checks(repo_record("tgt.example", "org/lean", actions_enabled=True))
        self.assertEqual(enabled.returncode, 1)
        self.assertIn("GitHub Actions", enabled.stderr)
        rules = {"stable": [{"type": "pull_request"}], "integration": [{"type": "required_signatures"}]}
        ruled = repo_record("tgt.example", "org/lean", branch_rules=rules)
        remove_tree(self.tmp / "source.git"); remove_tree(self.tmp / "target.git")
        (self.tmp / "manifest.json").unlink()
        unsigned = self.run_checks(ruled, "--rules-reviewed")
        self.assertEqual(unsigned.returncode, 1)
        self.assertIn("signed", unsigned.stderr)
        ruled["branch_rules"] = {"stable": [{"type": "pull_request"}]}
        remove_tree(self.tmp / "target.git")
        self.assertEqual(self.run_checks(ruled).returncode, 1)
        remove_tree(self.tmp / "target.git")
        ok = self.run_checks(ruled, "--rules-reviewed")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(all(c["host"] == "tgt.example" for c in self.calls()))


class VerifyTests(GitTestCase):
    def test_pass_and_hard_failures(self):
        src, target = self.published()
        mirror = self.mirror(target)
        result = self.verify(mirror, "--source-commits", self.source_commits(src),
                             "--report", self.tmp / "report.json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads((self.tmp / "report.json").read_text())
        self.assertEqual(report["result"], "pass")
        self.assertEqual(self.verify(mirror).returncode, 3)
        run(["git", f"--git-dir={mirror}", "update-ref", "refs/tags/v1", "refs/heads/stable"])
        extra = self.verify(mirror, "--source-commits", self.source_commits(src))
        self.assertEqual(extra.returncode, 1)
        self.assertIn("ref-set", extra.stdout)

    def test_source_overlap_fails(self):
        src, target = self.published()
        src.git("push", "-q", target.path.as_uri(),
                src.rev("refs/heads/stable") + ":refs/heads/leak")
        result = self.verify(self.mirror(target), "--source-commits", self.source_commits(src))
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL   source-commits", result.stdout)

    def test_submodules_and_archive_references(self):
        files = {"README.md": "see old-org/large-repo\n", "lib": ("gitlink", "1" * 40),
                 ".gitmodules": '[submodule "lib"]\n\tpath = lib\n\turl = ../shared-lib.git\n'}
        src, target = self.published("equal", base_files=files)
        mirror = self.mirror(target)
        commits = self.source_commits(src)
        result = self.verify(mirror, "--source-commits", commits,
                             "--archive-reference", "old-org/large-repo")
        self.assertEqual(result.returncode, 3, result.stdout)
        self.assertIn("../shared-lib.git", result.stdout)
        self.assertIn("README.md", result.stdout)
        self.assertEqual(self.verify(mirror, "--source-commits", commits,
                                     "--submodules-reviewed").returncode, 0)


@unittest.skipUnless(HAS_LFS, "git-lfs not installed")
class LfsTests(GitTestCase):
    ATTRS = "*.bin filter=lfs diff=lfs merge=lfs -text\n"

    def lfs_source(self, maint_extra=None, base_extra=None):
        good = "good payload\n"
        _, pointer = lfs_pointer(good)
        base = {".gitattributes": self.ATTRS, "asset.bin": pointer, **(base_extra or {})}
        src = source_repo(self.tmp, "diverged", base_files=base,
                          integration_files={**base, "integration.txt": "integration\n", **(maint_extra or {})})
        store_lfs(src.path, good)
        return src, good

    def publish_lfs(self, src, *extra):
        self.assertEqual(self.build(src).returncode, 0)
        target = Repo(self.tmp / "target.git")
        result = self.publish(src, target, "--no-api-checks", "--apply", *extra)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return target

    def verify_lfs(self, src, target):
        return self.verify(self.mirror(target), "--source-commits", self.source_commits(src),
                           "--lfs-url", target.path.as_uri())

    def test_publish_uploads_and_verify_passes(self):
        src, good = self.lfs_source()
        target = self.publish_lfs(src)
        oid = hashlib.sha256(good.encode()).hexdigest()
        self.assertTrue((target.path / "lfs/objects" / oid[:2] / oid[2:4] / oid).exists())
        result = self.verify_lfs(src, target)
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_development_named_with_base_suffix_uploads_its_own_lfs_payload(self):
        content = "development-only object\n"
        _, pointer = lfs_pointer(content)
        src, _ = self.lfs_source(maint_extra={"dev.bin": pointer})
        store_lfs(src.path, content)
        args = ("--base-branch", "trunk", "--development-branch", "dev/BASE",
                "--main-ref", "refs/heads/stable", "--maint-ref", "refs/heads/integration")
        built = self.build(src, branches=args)
        self.assertEqual(built.returncode, 0, built.stderr)
        target = Repo(self.tmp / "target.git")
        result = self.publish(src, target, "--no-api-checks", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        verified = self.verify_lfs(src, target)
        self.assertEqual(verified.returncode, 0, verified.stdout)

    def test_missing_target_object_fails(self):
        src, good = self.lfs_source()
        target = self.publish_lfs(src)
        remove_tree(target.path / "lfs")
        result = self.verify_lfs(src, target)
        self.assertEqual(result.returncode, 1, result.stdout)

    def test_shared_lfs_cache_cannot_mask_missing_target_object(self):
        src, _ = self.lfs_source()
        target = self.publish_lfs(src)
        remove_tree(target.path / "lfs")
        # The file:// server runs locally too; keep its storage separate from the client's global cache.
        target.git("config", "lfs.storage", str(target.path / "lfs"))
        global_config = self.tmp / "global-config"
        run(["git", "config", "--file", global_config, "lfs.storage", src.path / "lfs"])
        result = self.verify(self.mirror(target), "--source-commits", self.source_commits(src),
                             "--lfs-url", target.path.as_uri(),
                             env={**BASE_ENV, "GIT_CONFIG_GLOBAL": str(global_config)})
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL   lfs-fetch", result.stdout)

    def test_lfs_objects_only_in_common_base_are_verified(self):
        content = "base-only payload\n"
        _, pointer = lfs_pointer(content)
        src = source_repo(self.tmp, base_files={".gitattributes": self.ATTRS, "old.bin": pointer},
                          stable_files={"stable": "current\n"}, integration_files={"integration": "current\n"})
        store_lfs(src.path, content)
        target = self.publish_lfs(src)
        result = self.verify_lfs(src, target)
        self.assertEqual(result.returncode, 0, result.stdout)
        base = json.loads((self.tmp / "manifest.json").read_text())["baseline"]["base"]["commit"]
        self.assertIn("PASS   lfs-fsck." + base, result.stdout)
        remove_tree(target.path / "lfs")
        self.assertEqual(self.verify_lfs(src, target).returncode, 1)

    def test_invalid_pointer_on_maintenance_branch_fails(self):
        src, _ = self.lfs_source(maint_extra={"raw.bin": "not a pointer\n"})
        target = self.publish_lfs(src)
        result = self.verify_lfs(src, target)
        self.assertEqual(result.returncode, 1, result.stdout)
        manifest = json.loads((self.tmp / "manifest.json").read_text())
        self.assertIn("FAIL   lfs-fsck." + manifest["target_refs"]["refs/heads/integration"], result.stdout)

    def test_lfsconfig_cannot_redirect_verification(self):
        decoy = Repo(self.tmp / "decoy.git")
        src, good = self.lfs_source(
            base_extra={".lfsconfig": f"[lfs]\n\turl = {decoy.path.as_uri()}\n"})
        store_lfs(decoy.path, good)
        target = self.publish_lfs(src, "--lfsconfig-reviewed")
        remove_tree(target.path / "lfs")
        result = self.verify_lfs(src, target)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("REVIEW lfsconfig", result.stdout)


class RecreateConfigTests(GitTestCase, MockGhMixin):
    CONFIRM = "src.example/org/source -> tgt.example/org/target\n"

    def recreate(self, state, apply=True):
        env = self.mock_env(state)
        args = ["--source", "org/source", "--target", "org/target",
                "--source-host", "src.example", "--target-host", "tgt.example"]
        return script("recreate-config.sh", *args, *(["--apply"] if apply else []),
                      env=env, input=self.CONFIRM)

    def test_large_configuration_is_streamed_without_logging_values(self):
        variables = [{"name": f"VAR_{i}", "value": "synthetic-private-value-" * 100} for i in range(40)]
        source = repo_record("src.example", "org/source", variables=variables)
        source["environments"] = {"staging": environment(variables=variables)}
        result = self.recreate(two_hosts(source), apply=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VAR_39", result.stdout)
        self.assertNotIn("synthetic-private-value-", result.stdout + result.stderr)
        self.assertEqual(self.writes(), [])

    def test_case_variant_environment_is_not_overwritten(self):
        state = two_hosts()
        state["hosts"]["src.example"]["repos"]["org/source"]["environments"] = {
            "Production": environment(30)}
        state["hosts"]["tgt.example"]["repos"]["org/target"]["environments"] = {
            "production": environment(5)}
        result = self.recreate(state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse([w for w in self.writes() if "/environments/" in w["route"]])
        env = self.state()["hosts"]["tgt.example"]["repos"]["org/target"]["environments"]
        self.assertEqual(env["production"]["protection_rules"][0]["wait_timer"], 5)

    def test_environment_lookup_failures_abort_without_environment_writes(self):
        for on_call in (1, 2, 3):
            for response in ("error", "malformed"):
                with self.subTest(on_call=on_call, response=response):
                    source = repo_record("src.example", "org/source",
                                         environments={"prod": environment(30)})
                    state = two_hosts(source)
                    failure = {"host": "tgt.example", "method": "GET",
                               "route": "repos/org/target/environments", "on_call": on_call}
                    if response == "malformed":
                        failure["response"] = [{"environments": [{"name": None}]}]
                    state["errors"] = [failure]
                    result = self.recreate(state)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn("target environments", result.stderr)
                    self.assertFalse([w for w in self.writes() if "/environments/" in w["route"]])
                    if on_call < 3:
                        self.assertEqual(self.writes(), [])

    def test_environment_appearing_during_apply_is_preserved_even_if_recheck_fails(self):
        for fail_recheck in (False, True):
            with self.subTest(fail_recheck=fail_recheck):
                source = repo_record("src.example", "org/source",
                                     environments={"Production": environment(30)})
                target = repo_record("tgt.example", "org/target",
                                     environments={"production": environment(60)})
                state = two_hosts(source, target)
                state["errors"] = [
                    {"route": "repos/org/target/environments", "on_call": n,
                     "response": [{"environments": []}]} for n in (1, 2)]
                if fail_recheck:
                    state["errors"].append({"route": "repos/org/target/environments", "on_call": 3})
                result = self.recreate(state)
                self.assertEqual(result.returncode, 1 if fail_recheck else 0, result.stderr)
                self.assertFalse([w for w in self.writes() if "/environments/" in w["route"]])
                actual = self.state()["hosts"]["tgt.example"]["repos"]["org/target"]["environments"]
                self.assertEqual(actual["production"]["protection_rules"][0]["wait_timer"], 60)

    def test_null_description_clears_target(self):
        source = repo_record("src.example", "org/source")
        source["repo"]["description"] = None
        target = repo_record("tgt.example", "org/target")
        target["repo"]["description"] = "stale"
        result = self.recreate(two_hosts(source, target))
        self.assertEqual(result.returncode, 0, result.stderr)
        patch = next(w for w in self.writes() if w["route"] == "repos/org/target")
        self.assertEqual(patch["body"]["description"], "")

    def test_blocked_environments_stop_before_writes(self):
        cases = {
            "custom-rules": (environment(custom_rules=[{"id": 1, "enabled": True,
                                                        "app": {"slug": "gate"}}]), None),
            "custom-unreadable": (environment(), "deployment_protection_rules"),
            "custom-count": (environment(custom_total_count=2), None),
            "reviewers": ({"protection_rules": [{"type": "required_reviewers"}],
                           "deployment_branch_policy": None}, None),
        }
        for label, (env, error) in cases.items():
            with self.subTest(label):
                state = two_hosts()
                state["hosts"]["src.example"]["repos"]["org/source"]["environments"] = {"prod": env}
                if error:
                    state["errors"] = [{"route": f"repos/org/source/environments/prod/{error}"}]
                result = self.recreate(state)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("blocked", result.stderr)
                self.assertEqual(self.writes(), [])
        state = two_hosts()
        state["hosts"]["src.example"]["repos"]["org/source"]["environments"] = {
            "Prödüction": environment()}
        result = self.recreate(state)
        self.assertEqual(result.returncode, 1)
        self.assertIn("blocked-non-ascii-name", result.stderr)

    def test_creates_environment_cross_host_without_logging_values(self):
        source = repo_record("src.example", "org/source",
                             variables=[{"name": "REPO_VAR", "value": "repo-value-456"}])
        source["environments"] = {"staging": environment(
            10, {"protected_branches": False, "custom_branch_policies": True},
            patterns=[{"name": "release/*", "type": "branch"}, {"name": "v*", "type": "tag"}],
            variables=[{"name": "ENV_VAR", "value": "env-value-123"}], secrets=["TOKEN"])}
        result = self.recreate(two_hosts(source))
        self.assertEqual(result.returncode, 0, result.stderr)
        for value in ("repo-value-456", "env-value-123"):
            self.assertNotIn(value, result.stdout + result.stderr)
        staging = self.state()["hosts"]["tgt.example"]["repos"]["org/target"]["environments"]["staging"]
        self.assertEqual(staging["protection_rules"][0]["wait_timer"], 10)
        self.assertEqual(sorted(p["name"] for p in staging["patterns"]), ["release/*", "v*"])
        self.assertEqual(staging["variables"], [{"name": "ENV_VAR", "value": "env-value-123"}])
        calls = self.calls()
        self.assertTrue(all(c["host"] == "tgt.example" for c in calls if c["method"] != "GET"))
        self.assertTrue(all(c["host"] == "src.example" for c in calls
                            if c["route"].startswith("repos/org/source")))
        for call in calls:
            if call["route"].endswith("/variables") and call["method"] == "GET":
                self.assertEqual(call["query"].get("per_page"), "30", call)

    def test_refusals_and_dry_run(self):
        result = self.recreate(two_hosts(), apply=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.writes(), [])
        archived = repo_record("tgt.example", "org/target")
        archived["repo"]["archived"] = True
        self.assertEqual(self.recreate(two_hosts(target=archived)).returncode, 1)
        same = {"hosts": {"src.example": {"repos": {
            "org/source": repo_record("src.example", "org/source"),
            "org/target": repo_record("src.example", "Org/Source")}}}}
        env = self.mock_env(same)
        result = script("recreate-config.sh", "--source", "org/source", "--target", "org/target",
                        "--source-host", "src.example", "--target-host", "src.example", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("same repository", result.stderr)


class ParityTests(GitTestCase, MockGhMixin):
    def parity(self, state, exceptions=None):
        env = self.mock_env(state)
        path = self.tmp / "exceptions.json"
        path.write_text(json.dumps(exceptions if exceptions is not None else
                                   {"manual_checks": {k: EVIDENCE for k in MANUAL}}))
        report = self.tmp / "parity.json"
        result = script("validate-config-parity.sh", "--source", "org/source",
                        "--target", "org/target", "--source-host", "src.example",
                        "--target-host", "tgt.example", "--exceptions", path,
                        "--report", report, env=env)
        return result, (json.loads(report.read_text()) if report.exists() else None)

    def test_large_configuration_is_compared_without_command_line_payloads(self):
        variables = [{"name": f"VAR_{i}", "value": "synthetic-private-value-" * 100} for i in range(40)]
        source = repo_record("src.example", "org/source", variables=variables,
                             environments={"prod": environment(variables=variables)})
        target = repo_record("tgt.example", "org/target", variables=variables,
                             environments={"prod": environment(variables=variables)})
        result, report = self.parity(two_hosts(source, target))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("actions.environments.prod.variables.value.VAR_39", report["matches"])
        self.assertNotIn("synthetic-private-value-", result.stdout + json.dumps(report))

    def test_matching_configuration_passes(self):
        state = two_hosts()
        for host, name in (("src.example", "org/source"), ("tgt.example", "org/target")):
            state["hosts"][host]["repos"][name]["environments"] = {"prod": environment(5)}
        result, report = self.parity(state)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("actions.environments.prod.wait_timer", report["matches"])

    def test_unknown_field_does_not_hide_environment_difference(self):
        state = two_hosts()
        source = state["hosts"]["src.example"]["repos"]["org/source"]
        target = state["hosts"]["tgt.example"]["repos"]["org/target"]
        del target["repo"]["allow_auto_merge"]
        source["environments"] = {"Production": environment(30)}
        target["environments"] = {"production": environment(5, custom_rules=[
            {"id": 1, "enabled": True, "app": {"slug": "gate"}}])}
        result, report = self.parity(state)
        self.assertEqual(result.returncode, 1)
        items = [d["item"] for d in report["differences"]]
        for item in ("actions.environments.production.name",
                     "actions.environments.production.wait_timer",
                     "actions.environments.production.custom_protection_rules"):
            self.assertIn(item, items)
        self.assertEqual(report["unknown_unresolved"], ["repository.allow_auto_merge"])

    def test_unknown_environment_field_does_not_mask_known_timer_mismatch(self):
        state = two_hosts()
        source = state["hosts"]["src.example"]["repos"]["org/source"]
        target = state["hosts"]["tgt.example"]["repos"]["org/target"]
        source["environments"] = {"prod": environment(30), "staging": environment()}
        target["environments"] = {"prod": environment(5),
                                  "staging": environment(omit=["deployment_branch_policy"])}
        exceptions = {"manual_checks": {k: EVIDENCE for k in MANUAL},
                      "unknown_evidence": {
                          "actions.environments.staging.deployment_branch_policy": EVIDENCE,
                          "actions.environments.staging.deployment_branch_patterns": EVIDENCE}}
        result, report = self.parity(state, exceptions)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual([d["item"] for d in report["differences"]],
                         ["actions.environments.prod.wait_timer"])
        self.assertEqual(report["unknown_unresolved"], [])

    def test_variable_values_are_never_reported(self):
        state = two_hosts()
        state["hosts"]["src.example"]["repos"]["org/source"]["variables"] = [
            {"name": "URL", "value": "source-secretish"}]
        state["hosts"]["tgt.example"]["repos"]["org/target"]["variables"] = [
            {"name": "URL", "value": "target-secretish"}]
        result, report = self.parity(state)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(report["differences"], [{"item": "actions.variables.value.URL",
                                                  "class": "difference"}])
        text = result.stdout + (self.tmp / "parity.json").read_text()
        self.assertNotIn("secretish", text)

    def test_exceptions_schema(self):
        legacy = {"intentional_differences": {}, "manual_checks": {k: "done" for k in MANUAL}}
        result, _ = self.parity(two_hosts(), legacy)
        self.assertEqual(result.returncode, 2)
        pending = {"manual_checks": {**{k: EVIDENCE for k in MANUAL},
                                     "secret_values": {**EVIDENCE, "status": "remediation-pending"}}}
        result, report = self.parity(two_hosts(), pending)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(report["remediation_pending"], ["manual.secret_values"])
        missing = {"manual_checks": {k: EVIDENCE for k in MANUAL[1:]}}
        result, report = self.parity(two_hosts(), missing)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(report["missing_manual_categories"], ["secret_values"])

    def test_unknown_evidence_and_unused_exceptions(self):
        state = two_hosts()
        del state["hosts"]["tgt.example"]["repos"]["org/target"]["org_secrets"]
        approval = {"reason": "approved", "approver": "lead", "reference": "MIG-2",
                    "date": "2026-01-02"}
        exceptions = {"manual_checks": {k: EVIDENCE for k in MANUAL},
                      "unknown_evidence": {"actions.organization_secrets.names": EVIDENCE},
                      "intentional_differences": {"topics": approval}}
        result, report = self.parity(state, exceptions)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(report["unknown_with_evidence"][0]["item"],
                         "actions.organization_secrets.names")
        self.assertEqual(report["unused_exceptions"]["intentional_differences"], ["topics"])
        self.assertTrue(all(c["host"] == "src.example" for c in self.calls()
                            if c["route"].startswith("repos/org/source")))


if __name__ == "__main__":
    unittest.main()
