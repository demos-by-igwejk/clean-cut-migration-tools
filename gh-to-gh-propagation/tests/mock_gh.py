#!/usr/bin/env python3
"""Minimal stand-in for `gh` used by test_migration_scripts.py.

State lives in the JSON file named by MOCK_GH_STATE:
  {"hosts": {HOST: {"repos": {"owner/repo": REPO}}},
   "errors": [{"route": "repos/o/r/...", "host": optional, "method": optional,
               "on_call": optional, "response": optional}],
   "unauthenticated": [HOST, ...]}
REPO keys: repo (GET repos/o/r body), topics, variables [{name, value}], secrets [names],
org_variables / org_secrets ([names]; absent means 403), actions_enabled, hooks, rulesets,
branch_rules {branch: [rules]}, environments {NAME: ENV}.
ENV keys: protection_rules, deployment_branch_policy, patterns [{name, type}],
custom_rules [...], custom_total_count, variables [{name, value}], secrets [names], omit [keys].
Every invocation is appended to MOCK_GH_LOG as JSON.
"""
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

STATE_PATH = Path(os.environ["MOCK_GH_STATE"])
LOG_PATH = Path(os.environ["MOCK_GH_LOG"])


def fail(message, status=404):
    print(f"gh: {message} (HTTP {status})", file=sys.stderr)
    sys.exit(1)


def find_key(mapping, name):
    return next((k for k in mapping if k.lower() == name.lower()), None)


def main():
    args = sys.argv[1:]
    state = json.loads(STATE_PATH.read_text())
    if args[:2] == ["auth", "status"]:
        host = args[args.index("--hostname") + 1] if "--hostname" in args else "github.com"
        with LOG_PATH.open("a") as log:
            log.write(json.dumps({"auth": host}) + "\n")
        sys.exit(1 if host in state.get("unauthenticated", []) else 0)
    if not args or args[0] != "api":
        fail("unsupported mock command: " + " ".join(args), 400)

    host, method, route, body = "github.com", "GET", None, None
    paginate = slurp = False
    headers = []
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--hostname":
            host = args[i + 1]; i += 2
        elif arg == "-H":
            headers.append(args[i + 1]); i += 2
        elif arg == "--method":
            method = args[i + 1]; i += 2
        elif arg == "--input":
            body = json.loads(sys.stdin.read() or "null"); i += 2
        elif arg == "--paginate":
            paginate = True; i += 1
        elif arg == "--slurp":
            slurp = True; i += 1
        else:
            route = arg; i += 1
    if slurp and not paginate:
        fail("--slurp requires --paginate", 400)
    split = urlsplit(route)
    path, query = split.path, {k: v[0] for k, v in parse_qs(split.query).items()}
    with LOG_PATH.open("a") as log:
        log.write(json.dumps({"host": host, "method": method, "route": path, "query": query,
                              "body": body, "headers": headers}) + "\n")
    for err in state.get("errors", []):
        if err["route"] == path and err.get("host", host) == host and \
                err.get("method", method) == method:
            count = sum(1 for line in LOG_PATH.read_text().splitlines()
                        if (call := json.loads(line)).get("route") == path
                        and call.get("host") == host and call.get("method") == method)
            if "on_call" in err and count != err["on_call"]:
                continue
            if "response" in err:
                print(json.dumps(err["response"]))
                return
            fail("injected failure for " + path, err.get("status", 403))

    parts = path.split("/")
    if len(parts) < 3 or parts[0] != "repos":
        fail("unsupported route " + path, 400)
    repos = state["hosts"].get(host, {}).get("repos", {})
    key = find_key(repos, "/".join(parts[1:3]))
    if key is None:
        fail("Not Found")
    repo = repos[key]
    rest = parts[3:]

    def save():
        STATE_PATH.write_text(json.dumps(state))

    def env_key(name):
        return find_key(repo.setdefault("environments", {}), unquote(name))

    result = None
    if method != "GET":
        if not rest and method == "PATCH":
            repo["repo"].update(body)
            result = repo["repo"]
        elif rest == ["topics"] and method == "PUT":
            repo["topics"] = body["names"]
            result = {"names": body["names"]}
        elif rest == ["actions", "variables"] and method == "POST":
            repo.setdefault("variables", []).append({"name": body["name"], "value": body["value"]})
            result = {}
        elif rest[:2] == ["actions", "variables"] and len(rest) == 3 and method == "PATCH":
            for var in repo.get("variables", []):
                if var["name"].lower() == unquote(rest[2]).lower():
                    var["value"] = body["value"]
            result = {}
        elif rest[0] == "environments" and len(rest) == 2 and method == "PUT":
            name = unquote(rest[1])
            k = env_key(rest[1]) or name
            env = repo["environments"].setdefault(k, {})
            rules = []
            if body.get("wait_timer"):
                rules.append({"type": "wait_timer", "wait_timer": body["wait_timer"]})
            if body.get("reviewers"):
                rules.append({"type": "required_reviewers", "reviewers": body["reviewers"],
                              "prevent_self_review": bool(body.get("prevent_self_review"))})
            if body.get("deployment_branch_policy"):
                rules.append({"type": "branch_policy"})
            env["protection_rules"] = rules
            env["deployment_branch_policy"] = body.get("deployment_branch_policy")
            result = {"name": k, **env}
        elif rest[0] == "environments" and rest[2:] == ["deployment-branch-policies"] and \
                method == "POST":
            env = repo["environments"][env_key(rest[1])]
            item = {"id": len(env.get("patterns", [])) + 1, "name": body["name"],
                    "type": body.get("type", "branch")}
            env.setdefault("patterns", []).append({"name": item["name"], "type": item["type"]})
            result = item
        elif rest[0] == "environments" and rest[2:] == ["variables"] and method == "POST":
            env = repo["environments"][env_key(rest[1])]
            env.setdefault("variables", []).append({"name": body["name"], "value": body["value"]})
            result = {}
        else:
            fail(f"unsupported write {method} {path}", 400)
        save()
    elif not rest:
        result = dict(repo["repo"])
    elif rest == ["topics"]:
        result = {"names": repo.get("topics", [])}
    elif rest == ["actions", "variables"]:
        result = {"total_count": len(repo.get("variables", [])), "variables": repo.get("variables", [])}
    elif rest == ["actions", "secrets"]:
        result = {"secrets": [{"name": n} for n in repo.get("secrets", [])]}
    elif rest in (["actions", "organization-variables"], ["actions", "organization-secrets"]):
        field = "org_variables" if rest[1].endswith("variables") else "org_secrets"
        if field not in repo:
            fail("Resource not accessible by integration", 403)
        kind = "variables" if field == "org_variables" else "secrets"
        result = {kind: [{"name": n} for n in repo[field]]}
    elif rest == ["actions", "permissions"]:
        result = {"enabled": repo.get("actions_enabled", False), "allowed_actions": "all"}
    elif rest == ["hooks"]:
        result = repo.get("hooks", [])
    elif rest == ["rulesets"]:
        result = repo.get("rulesets", [])
    elif rest[:2] == ["rules", "branches"]:
        result = repo.get("branch_rules", {}).get(unquote("/".join(rest[2:])), [])
    elif rest == ["environments"]:
        envs = repo.get("environments", {})
        result = {"total_count": len(envs), "environments": [{"name": n} for n in envs]}
    elif rest[0] == "environments":
        k = env_key(rest[1])
        if k is None:
            fail("Not Found")
        env = repo["environments"][k]
        sub = rest[2:]
        if not sub:
            result = {"name": k, "protection_rules": env.get("protection_rules", []),
                      "deployment_branch_policy": env.get("deployment_branch_policy")}
            for omitted in env.get("omit", []):
                result.pop(omitted, None)
        elif sub == ["deployment-branch-policies"]:
            result = {"branch_policies": env.get("patterns", [])}
        elif sub == ["deployment_protection_rules"]:
            rules = env.get("custom_rules", [])
            result = {"total_count": env.get("custom_total_count", len(rules)),
                      "custom_deployment_protection_rules": rules}
        elif sub == ["variables"]:
            result = {"variables": env.get("variables", [])}
        elif sub == ["secrets"]:
            result = {"secrets": [{"name": n} for n in env.get("secrets", [])]}
    if result is None:
        fail("unsupported route " + path, 400)
    print(json.dumps([result] if slurp else result))


main()
