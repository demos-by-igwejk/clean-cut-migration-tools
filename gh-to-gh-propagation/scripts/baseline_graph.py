#!/usr/bin/env python3
"""Plan, construct and check the retained Git snapshot graph."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

from runtime import check_windows_refs


PLAN = "lean-baseline-plan/v1"
MANIFEST = "lean-baseline-manifest/v2"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)


def git(*args, input=None):
    # Git plumbing protocols require LF on stdin even under native Windows Python.
    data = input.encode("utf-8") if input is not None else None
    return subprocess.run(["git", *args], input=data, stdout=subprocess.PIPE,
                          check=True).stdout.decode("utf-8").strip()


class Repo:
    def __init__(self, path):
        os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
        self.option = f"--git-dir={path}"
        require(self.run("rev-parse", "--is-shallow-repository") == "false",
                "shallow repository; use a full mirror")
        require(not Path(self.run("rev-parse", "--git-path", "info/grafts")).exists(),
                "info/grafts rewrites apparent parentage; use a clean mirror")
        self.object_format = self.run("rev-parse", "--show-object-format")

    def run(self, *args, input=None):
        return git(self.option, *args, input=input)

    def bases(self, a, b):
        result = subprocess.run(["git", self.option, "merge-base", "--all", a, b],
                                stdout=subprocess.PIPE, encoding="ascii")
        if result.returncode == 1 and not result.stdout:
            return []
        result.check_returncode()
        bases = result.stdout.splitlines()
        require(bases, f"merge-base returned no result for {a} and {b} on success")
        return bases


def validate_mapping(default, branches):
    require(isinstance(branches, list) and branches, "at least one branch mapping required")
    targets = set()
    for branch in branches:
        name, ref = branch["target"], branch["source_ref"]
        require(isinstance(name, str) and name and not name.startswith("-"), "invalid target name")
        git("check-ref-format", "refs/heads/" + name)
        git("check-ref-format", "--branch", name)
        require(name not in targets, f"duplicate target branch: {name}")
        targets.add(name)
        require(isinstance(ref, str) and ref.startswith("refs/"), "expected full source ref")
        git("check-ref-format", ref)
    require(default in targets, "default must be a selected target branch")
    for name in targets:
        parts = name.split("/")
        require(not any("/".join(parts[:i]) in targets for i in range(1, len(parts))),
                f"branch directory prefix collision: {name}")
    if os.name == "nt":
        check_windows_refs(["refs/heads/" + name for name in targets])


def inspect(repo, selection):
    branches = []
    require(isinstance(selection, dict) and isinstance(selection.get("mappings"), list),
            "expected a mapping file with default and mappings")
    for row in selection["mappings"]:
        require(isinstance(row, dict), "expected a branch mapping object")
        name = row["target"]
        ref = row.get("source_ref")
        if ref in ("", None):
            ref = "refs/heads/" + name
        branches.append({"target": name, "source_ref": ref})
    validate_mapping(selection["default"], branches)
    tips = {}
    for row in branches:
        ref = row["source_ref"]
        if ref not in tips:
            oid = repo.run("show-ref", "--verify", "--hash", ref)
            require(repo.run("cat-file", "-t", oid) == "commit",
                    f"{ref} must point directly to a commit (not an annotated tag)")
            tips[ref] = oid
        row["source_commit"] = tips[ref]

    # Process each pair once, including pairs involving newly discovered bases.
    # A bridge can have incomparable parents from entirely unrelated histories.
    retained = sorted(set(tips.values()))
    ancestors = {oid: set() for oid in retained}
    for i, a in enumerate(retained):
        for b in retained[:i]:
            if a in ancestors[b] or b in ancestors[a]:
                continue  # The known ancestor is already the only best base of this pair.
            for base in repo.bases(a, b):
                if base not in ancestors:
                    ancestors[base] = set()
                    retained.append(base)
                if base != a:
                    ancestors[a].add(base)
                if base != b:
                    ancestors[b].add(base)

    nodes = {}
    for oid in sorted(retained, key=lambda x: (len(ancestors[x]), x)):
        older = {grandparent for parent in ancestors[oid] for grandparent in ancestors[parent]}
        parents = sorted(ancestors[oid] - older)
        tree = repo.run("rev-parse", f"{oid}^{{tree}}")
        nodes[oid] = {"source_tree": tree, "parents": parents, "tree": tree}
    return {"schema": PLAN, "default_branch": selection["default"], "branches": branches, "nodes": nodes}


def full_oid(value, fmt):
    size = {"sha1": 40, "sha256": 64}[fmt]
    require(isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{size}}}", value),
            f"expected full {fmt} object ID, found {value!r}")


def check_approval(repo, current, approved):
    require(isinstance(approved, dict) and isinstance(approved.get("nodes"), dict),
            "expected an approved graph plan with nodes")
    for oid, node in current["nodes"].items():
        require(oid in approved["nodes"], f"source drift or incomplete plan: missing snapshot {oid}")
        tree = approved["nodes"][oid]["tree"]
        full_oid(tree, repo.object_format)
        if tree != node["source_tree"]:
            require(repo.run("cat-file", "-t", tree) == "tree", f"approved override {tree} is not a tree")
        node["tree"] = tree
    require(current == approved, "source drift or changed approval: mapping, source trees or parents differ")


def construction_refs(prefix, target_refs, *, legacy=False):
    require(isinstance(prefix, str) and prefix.startswith("refs/"), "expected a full construction ref prefix")
    git("check-ref-format", prefix + "/heads/test")
    if not legacy:
        require(prefix.split("/")[1] not in {"heads", "tags", "replace", "remotes"},
                "construction refs must use a separate namespace")
    refs = {prefix + "/heads/" + ref[len("refs/heads/"):]: oid for ref, oid in target_refs.items()}
    if os.name == "nt":
        check_windows_refs(refs)
    return refs


def check_objects(repo, manifest):
    nodes = manifest["nodes"]
    expected = {node["commit"]: (node["tree"], [nodes[p]["commit"] for p in node["parents"]])
                for node in nodes.values()}
    tips = set(manifest["target_refs"].values())
    # Compare every direct edge (including every empty parent list), not just tip counts.
    rows = repo.run("log", "--no-show-signature", "--format=%H%x09%T%x09%P",
                    f"--max-count={len(nodes) + 1}", "--stdin", input="".join(x + "\n" for x in tips))
    actual = {}
    for row in rows.splitlines():
        fields = row.split()
        actual[fields[0]] = (fields[1], fields[2:])
    require(actual == expected, "reachable synthetic graph differs from manifest (commits, trees, roots or parents)")


def build(repo, args, current):
    check_approval(repo, current, read_json(args.approved_plan))
    require(not args.manifest.exists(), f"manifest already exists: {args.manifest}")
    for value in (args.operator, args.approval):
        require(value.strip() and not any(c in value for c in "\r\n\0"), "operator and approval must be single-line")
    identities = {role.lower(): repo.run("var", f"GIT_{role}_IDENT") for role in ("AUTHOR", "COMMITTER")}
    signing = ["-S" + args.signing_key] if args.signing_key else ["-S"] if args.sign else []
    nodes = current["nodes"]
    for oid, node in nodes.items():
        parents = [arg for p in node["parents"] for arg in ("-p", nodes[p]["commit"])]
        message = (f"Migration snapshot\n\nSource-Commit: {oid}\nSource-Tree: {node['source_tree']}\n"
                   f"Baseline-Tree: {node['tree']}\nMigration-Approval: {args.approval}\nMigration-Operator: {args.operator}\n")
        node["commit"] = repo.run("commit-tree", *signing, node["tree"], *parents, input=message)
    targets = {"refs/heads/" + b["target"]: nodes[b["source_commit"]]["commit"] for b in current["branches"]}
    refs = construction_refs(args.ref_prefix, targets)
    manifest = {**current, "schema": MANIFEST, "operator": args.operator, "approval": args.approval,
                "created_at_utc": datetime.now(timezone.utc).isoformat(), "git_version": git("--version"),
                "object_format": repo.object_format, "signed": bool(signing), "identities": identities,
                "target_refs": targets, "baseline": {"ref_prefix": args.ref_prefix, "commit_count": len(nodes),
                                                     "construction_refs": refs}}
    check_objects(repo, manifest)
    verifies = {b["source_ref"]: b["source_commit"] for b in current["branches"]}
    commands = "".join(f"verify {ref} {oid}\n" for ref, oid in verifies.items())
    commands += "".join(f"create {ref} {oid}\n" for ref, oid in refs.items())
    # Exclusive creation protects previous evidence. A failed ref transaction changes no refs.
    with args.manifest.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    try:
        repo.run("update-ref", "--stdin", input=commands)
    except (OSError, subprocess.CalledProcessError):
        args.manifest.unlink()
        raise
    print(f"MANIFEST={args.manifest}")


def legacy_manifest(m):
    source, baseline = m["source"], m["baseline"]
    root = source["merge_base"]["commit"]
    nodes = {}
    branches = []
    for old, new in (("merge_base", "base"), ("main", "main"), ("maintenance", "maintenance")):
        snapshot, synthetic = source[old], baseline[new]
        oid = snapshot["commit"]
        node = {"source_tree": snapshot["tree"], "tree": synthetic["tree"], "commit": synthetic["commit"],
                "parents": [] if oid == root else [root]}
        require(nodes.setdefault(oid, node) == node, "inconsistent legacy snapshot")
        if old != "merge_base":
            branches.append({"target": snapshot["branch"], "source_ref": snapshot["ref"], "source_commit": oid})
    a, b = [row["source_commit"] for row in branches]
    relation = ("equal" if a == b == root else "main-ancestor" if a == root else
                "maint-ancestor" if b == root else "diverged")
    require(m["relation"] == relation and not (a == b != root), "inconsistent legacy relation")
    suffix = "/heads/" + branches[0]["target"]
    prefixes = [ref[:-len(suffix)] for ref in baseline["construction_refs"] if ref.endswith(suffix)
                and ref[:-len(suffix)] + "/BASE" in baseline["construction_refs"]]
    require(len(prefixes) == 1, "invalid legacy construction refs")
    return {**m, "default_branch": branches[0]["target"], "branches": branches, "nodes": nodes,
            "baseline": {**baseline, "ref_prefix": prefixes[0]}}


def normalize(m):
    legacy = m["schema"] == "lean-baseline-manifest/v1"
    if legacy:
        m = legacy_manifest(m)
    else:
        require(m["schema"] == MANIFEST, "unsupported baseline manifest schema")
    nodes, branches, baseline = m["nodes"], m["branches"], m["baseline"]
    validate_mapping(m["default_branch"], branches)
    require(isinstance(nodes, dict) and type(m["signed"]) is bool and type(baseline["commit_count"]) is int and
            len(nodes) == baseline["commit_count"], "invalid manifest signing status or node count")
    sources = {}
    for row in branches:
        ref, oid = row["source_ref"], row["source_commit"]
        require(sources.setdefault(ref, oid) == oid, f"conflicting source commits for {ref}")
    for oid, node in nodes.items():
        for value in (oid, node["tree"], node["source_tree"], node["commit"]):
            full_oid(value, m["object_format"])
        parents = node["parents"]
        require(isinstance(parents, list) and len(parents) == len(set(parents))
                and all(p in nodes and p != oid for p in parents), f"invalid parents for {oid}")
    synthetic = {n["commit"] for n in nodes.values()}
    require(len(synthetic) == len(nodes) and synthetic.isdisjoint(nodes),
            "synthetic commits must be distinct and separate from the source history")
    targets = {"refs/heads/" + b["target"]: nodes[b["source_commit"]]["commit"] for b in branches}
    require(targets == m["target_refs"], "target refs differ from selected branches")
    refs = construction_refs(baseline["ref_prefix"], targets, legacy=legacy)
    if legacy:
        refs[baseline["ref_prefix"] + "/BASE"] = baseline["base"]["commit"]
    require(refs == baseline["construction_refs"], "construction refs differ from selected graph")
    return m


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "build", "normalize", "check-graph"):
        cmd = commands.add_parser(name)
        if name != "normalize":
            cmd.add_argument("--git-dir", required=True)
        if name in ("inspect", "build"):
            cmd.add_argument("--branches-file", required=True)
        if name != "inspect":
            cmd.add_argument("--manifest", type=Path, required=True)
        if name == "check-graph":
            cmd.add_argument("--construction", action="store_true")
        if name == "build":
            cmd.add_argument("--approved-plan", required=True)
            cmd.add_argument("--approval", required=True)
            cmd.add_argument("--operator", required=True)
            cmd.add_argument("--ref-prefix", default="refs/migration")
            group = cmd.add_mutually_exclusive_group()
            group.add_argument("--sign", action="store_true")
            group.add_argument("--signing-key")
    args = parser.parse_args()
    try:
        if args.command == "normalize":
            print(json.dumps(normalize(read_json(args.manifest))))
            return
        repo = Repo(args.git_dir)
        if args.command == "check-graph":
            m = read_json(args.manifest)  # Normalized by the caller before any checks or writes.
            check_objects(repo, m)
            if args.construction:
                # The construction mirror still contains the source: re-derive the exact graph.
                current = inspect(repo, {"default": m["default_branch"], "mappings": m["branches"]})
                approved = {**current, "branches": m["branches"],
                            "nodes": {k: {f: v for f, v in n.items() if f != "commit"} for k, n in m["nodes"].items()}}
                check_approval(repo, current, approved)
            return
        current = inspect(repo, read_json(args.branches_file))
        if args.command == "inspect":
            print(json.dumps(current, indent=2))
        else:
            build(repo, args, current)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    main()
