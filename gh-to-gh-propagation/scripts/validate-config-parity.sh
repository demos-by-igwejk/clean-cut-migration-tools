#!/usr/bin/env bash
# Compare a declared subset of repository configuration between two repositories.
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

usage() {
  cat <<'USAGE'
Usage: validate-config-parity.sh --source OWNER/REPO --target OWNER/REPO \
  --exceptions FILE [--source-host HOST] [--target-host HOST] [--report FILE]

Hosts default to $GH_HOST or github.com. API versions: SOURCE_GH_API_VERSION and
TARGET_GH_API_VERSION, else GH_API_VERSION, else 2026-03-10. The report defaults to
parity-report.json and is overwritten on each run. Read-only apart from the report.

Compared items: repository.<setting>, topics, actions.variables.names,
actions.variables.value.<NAME> (values never printed), actions.secrets.names-only,
actions.organization_variables.names, actions.organization_secrets.names, and per
environment (keyed by lowercase name) actions.environments.<name>.{presence, name,
wait_timer, deployment_branch_policy, deployment_branch_patterns,
protection_rule_types, prevent_self_review, custom_protection_rules,
variables.names, variables.value.<NAME>, secrets.names}.
An item is "unknown" when its field is missing or malformed in either response, or
when an optional endpoint cannot be read (organization variable and secret names, and
per environment the branch patterns, custom rules, variables and secrets). Only that
item is affected, and it needs unknown_evidence.

Exceptions file (JSON):
  intentional_differences: {ITEM: {reason, approver, reference, date}}
  unknown_evidence:        {ITEM: {status, owner, evidence, reference, date}}
  manual_checks:           {CATEGORY: {status, owner, evidence, reference, date}}
status is verified | approved-difference | not-applicable | remediation-pending; date is
YYYY-MM-DD. Every required manual category must be present.

Exit codes: 0 all compared items match or are approved, unknowns have evidence, and all
manual categories are recorded without pending remediation; 1 otherwise; 2 usage, missing
gh or jq, failed gh authentication, invalid exceptions file, source and target resolving
to the same repository, or a core API or runtime failure.
USAGE
}

usage_error() { printf 'ERROR: %s\n' "$*" >&2; usage >&2; exit 2; }

SOURCE=""
TARGET=""
SOURCE_HOST=""
TARGET_HOST=""
EXCEPTIONS=""
REPORT="parity-report.json"
while (($#)); do
  case "$1" in
    --source|--target|--source-host|--target-host|--exceptions|--report)
      (($# >= 2)) || usage_error "$1 requires a value"
      case "$1" in
        --source) SOURCE=$2 ;;
        --target) TARGET=$2 ;;
        --source-host) SOURCE_HOST=$2 ;;
        --target-host) TARGET_HOST=$2 ;;
        --exceptions) EXCEPTIONS=$2 ;;
        --report) REPORT=$2 ;;
      esac
      shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done
SOURCE_HOST=${SOURCE_HOST:-${GH_HOST:-github.com}}
TARGET_HOST=${TARGET_HOST:-${GH_HOST:-github.com}}
[[ "$SOURCE" =~ ^[^/]+/[^/]+$ && "$TARGET" =~ ^[^/]+/[^/]+$ ]] ||
  usage_error "source and target must be OWNER/REPO identifiers"
[[ -n "$EXCEPTIONS" && -r "$EXCEPTIONS" ]] || usage_error "--exceptions must name a readable file"
command -v gh >/dev/null && command -v jq >/dev/null || usage_error "gh and jq are required"

REQUIRED_MANUAL='["secret_values","environment_protection_and_tag_policies",
  "branch_protection_and_rulesets","permissions_and_teams","webhooks_apps_and_deploy_keys",
  "workflows_and_runners","lfs_security_and_metadata","oidc_and_cloud_trust",
  "dependabot_and_codespaces_secrets","organization_secret_and_variable_access"]'
jq -e '
  def text: type == "string" and length > 0;
  def day: type == "string" and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}$");
  def evidence: type == "object" and (.owner | text) and (.evidence | text) and
    (.reference | text) and (.date | day) and
    (.status | IN("verified", "approved-difference", "not-applicable", "remediation-pending"));
  type == "object" and
  ((.intentional_differences // {}) | type == "object" and all(.[]; type == "object" and
    (.reason | text) and (.approver | text) and (.reference | text) and (.date | day))) and
  ((.unknown_evidence // {}) | type == "object" and all(.[]; evidence)) and
  (.manual_checks | type == "object" and all(.[]; evidence))' "$EXCEPTIONS" >/dev/null 2>&1 ||
  usage_error "invalid exceptions file $EXCEPTIONS: every entry must be an object with the fields listed above (string-only entries from older versions are rejected)"

gh auth status --hostname "$SOURCE_HOST" >/dev/null 2>&1 || usage_error "gh is not authenticated to $SOURCE_HOST"
gh auth status --hostname "$TARGET_HOST" >/dev/null 2>&1 || usage_error "gh is not authenticated to $TARGET_HOST"
trap 'rc=$?; printf "ERROR: core API or runtime failure (exit %s, line %s).\n" "$rc" "$LINENO" >&2; exit 2' ERR

SOURCE_API_VERSION=${SOURCE_GH_API_VERSION:-${GH_API_VERSION:-2026-03-10}}
TARGET_API_VERSION=${TARGET_GH_API_VERSION:-${GH_API_VERSION:-2026-03-10}}
src() { gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_API_VERSION" "$@"; }
tgt() { gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_API_VERSION" "$@"; }
pages() {
  "$1" --paginate --slurp "$2" | jq -ce --arg k "$3" '
    if type == "array" and all(.[]; type == "object" and (.[$k] | type == "array"))
    then [.[] | .[$k][]] else error("response page is missing its \($k) array") end'
}
optional() {
  local out
  if out=$("$@" 2>/dev/null); then printf '%s\n' "$out"; else printf 'null\n'; fi
}
uri() { jq -rn --arg v "$1" '$v | @uri'; }

SETTING_FIELDS='["description","homepage","has_issues","has_projects","has_wiki",
  "has_discussions","allow_merge_commit","allow_squash_merge","allow_rebase_merge",
  "allow_auto_merge","delete_branch_on_merge","allow_update_branch",
  "web_commit_signoff_required","squash_merge_commit_title","squash_merge_commit_message",
  "merge_commit_title","merge_commit_message","visibility","default_branch","archived"]'

# collect SIDE REPO: set DOC to the normalized configuration of one repository.
collect() {
  local side=$1 repo=$2 repo_json topics variables secrets org_vars org_secrets env_names
  local envs='[]' name enc config base patterns custom env_vars env_secrets
  repo_json=$("$side" "repos/$repo")
  topics=$("$side" "repos/$repo/topics" | jq -ce '
    if (.names | type == "array") then .names | sort else error("topics lack names") end')
  variables=$(pages "$side" "repos/$repo/actions/variables?per_page=30" variables |
    jq -ce 'map(if has("name") and has("value") then {name, value}
      else error("variable lacks name or value") end) | sort_by(.name)')
  secrets=$(pages "$side" "repos/$repo/actions/secrets?per_page=100" secrets |
    jq -ce 'map(.name) | unique')
  org_vars=$(optional pages "$side" "repos/$repo/actions/organization-variables?per_page=30" \
    variables | jq -c 'if type == "array" then map(.name) | unique else null end')
  org_secrets=$(optional pages "$side" "repos/$repo/actions/organization-secrets?per_page=100" \
    secrets | jq -c 'if type == "array" then map(.name) | unique else null end')
  env_names=$(pages "$side" "repos/$repo/environments?per_page=100" environments |
    jq -ce 'map(if has("name") then .name else error("environment lacks name") end)')
  while IFS= read -r name; do
    [[ -n "$name" ]] || continue
    enc=$(uri "$name")
    config=$("$side" "repos/$repo/environments/$enc")
    base=$(jq -c --arg name "$name" '
      def policy_ok: . == null or (type == "object" and
        (.protected_branches | type == "boolean") and
        (.custom_branch_policies | type == "boolean") and
        .protected_branches != .custom_branch_policies);
      {name: $name, lname: ($name | ascii_downcase)}
      + (if (.protection_rules | type == "array") and all(.protection_rules[]; has("type")) then
          ([.protection_rules[] | select(.type == "wait_timer") | .wait_timer]) as $t
          | (if ($t | length) <= 1 and all($t[]; type == "number")
              then {wait_timer: (if ($t | length) == 1 then $t[0] else 0 end)} else {} end)
          + {protection_rule_types: ([.protection_rules[].type] | unique)}
          + {prevent_self_review: ([.protection_rules[] | select(.type == "required_reviewers")
              | .prevent_self_review] | if length == 0 then null else .[0] end)}
        else {} end)
      + (if has("deployment_branch_policy") and (.deployment_branch_policy | policy_ok)
          then {deployment_branch_policy: .deployment_branch_policy} else {} end)' <<<"$config")
    if jq -e '.deployment_branch_policy.custom_branch_policies == true' <<<"$base" >/dev/null; then
      patterns=$(optional pages "$side" \
        "repos/$repo/environments/$enc/deployment-branch-policies?per_page=100" branch_policies |
        jq -c 'if type == "array" and all(.[]; (.name | type == "string") and
          (.type == "branch" or .type == "tag")) then map({name, type}) | unique else null end')
    elif jq -e 'has("deployment_branch_policy")' <<<"$base" >/dev/null; then
      patterns='[]'
    else
      patterns=null
    fi
    custom=$(optional "$side" "repos/$repo/environments/$enc/deployment_protection_rules" | jq -c '
      if type == "object" and (.custom_deployment_protection_rules | type == "array") and
         .total_count == (.custom_deployment_protection_rules | length)
      then [.custom_deployment_protection_rules[] | {app: (.app.slug // "unknown"), enabled}]
        | sort_by(.app) else null end')
    env_vars=$(optional pages "$side" "repos/$repo/environments/$enc/variables?per_page=30" \
      variables | jq -c 'if type == "array" then map({name, value}) | sort_by(.name) else null end')
    env_secrets=$(optional pages "$side" "repos/$repo/environments/$enc/secrets?per_page=100" \
      secrets | jq -c 'if type == "array" then map(.name) | unique else null end')
    envs=$(printf '%s\n' "$envs" "$base" "$patterns" "$custom" "$env_vars" "$env_secrets" |
      jq -cs '
      .[0] as $old | .[1] as $base | .[2] as $p | .[3] as $c | .[4] as $v | .[5] as $s |
      $old + [$base
        + (if $p == null then {} else {deployment_branch_patterns: $p} end)
        + (if $c == null then {} else {custom_protection_rules: $c} end)
        + (if $v == null then {} else {variables: $v} end)
        + (if $s == null then {} else {secrets: $s} end)]')
  done < <(jq -r '.[]' <<<"$env_names")
  DOC=$(printf '%s\n' "$repo_json" "$topics" "$variables" "$secrets" "$org_vars" "$org_secrets" "$envs" |
    jq -cs --argjson fields "$SETTING_FIELDS" '
    .[0] as $repo | .[1] as $topics | .[2] as $variables | .[3] as $secrets |
    .[4] as $org_vars | .[5] as $org_secrets | .[6] as $envs |
    {identity: ($repo.html_url // "" | ascii_downcase | sub("^[a-z]+://"; "")),
     repository: (reduce $fields[] as $k ({};
       if ($repo | has($k)) then
         .[$k] = (if $k == "description" or $k == "homepage" then $repo[$k] // "" else $repo[$k] end)
       else . end)),
     topics: $topics, variables: $variables, secrets: $secrets,
     org_variables: $org_vars, org_secrets: $org_secrets, environments: $envs}')
}

collect src "$SOURCE"
SRC_DOC=$DOC
collect tgt "$TARGET"
DST_DOC=$DOC
SRC_ID=$(jq -r '.identity' <<<"$SRC_DOC")
DST_ID=$(jq -r '.identity' <<<"$DST_DOC")
[[ -n "$SRC_ID" && "$SRC_ID" != "$DST_ID" ]] || usage_error "source and target resolve to the same repository"

REPORT_JSON=$(printf '%s\n' "$SRC_DOC" "$DST_DOC" | jq -s \
  --argjson fields "$SETTING_FIELDS" --argjson required "$REQUIRED_MANUAL" \
  --slurpfile ex "$EXCEPTIONS" '
  def t($item; $sk; $dk; $s; $d; $show): {item: $item, sk: $sk, dk: $dk, s: $s, d: $d, show: $show};
  def common($a; $b): $a - ($a - $b);
  def value_of($list; $n): [$list[] | select(.name == $n) | .value][0];
  .[0] as $S | .[1] as $D |
  ["wait_timer", "deployment_branch_policy", "deployment_branch_patterns",
   "protection_rule_types", "prevent_self_review", "custom_protection_rules"] as $envfields
  | ($ex[0].intentional_differences // {}) as $intentional
  | ($ex[0].unknown_evidence // {}) as $unknown_ev
  | ($ex[0].manual_checks) as $manual
  | [
      ($fields[] as $f | t("repository." + $f; ($S.repository | has($f)); ($D.repository | has($f));
        $S.repository[$f]; $D.repository[$f]; true)),
      t("topics"; true; true; $S.topics; $D.topics; true),
      t("actions.variables.names"; true; true; [$S.variables[].name]; [$D.variables[].name]; true),
      (common([$S.variables[].name]; [$D.variables[].name])[] as $n
        | t("actions.variables.value." + $n; true; true;
            value_of($S.variables; $n); value_of($D.variables; $n); false)),
      t("actions.secrets.names-only"; true; true; $S.secrets; $D.secrets; true),
      t("actions.organization_variables.names"; $S.org_variables != null;
        $D.org_variables != null; $S.org_variables; $D.org_variables; true),
      t("actions.organization_secrets.names"; $S.org_secrets != null;
        $D.org_secrets != null; $S.org_secrets; $D.org_secrets; true),
      (([$S.environments[].lname] + [$D.environments[].lname] | unique)[] as $l
        | ([$S.environments[] | select(.lname == $l)][0]) as $se
        | ([$D.environments[] | select(.lname == $l)][0]) as $de
        | ("actions.environments." + $l) as $p
        | t($p + ".presence"; true; true; $se != null; $de != null; true),
          (if $se != null and $de != null then
            t($p + ".name"; true; true; $se.name; $de.name; true),
            ($envfields[] as $f | t($p + "." + $f; ($se | has($f)); ($de | has($f)); $se[$f]; $de[$f]; true)),
            t($p + ".variables.names"; ($se | has("variables")); ($de | has("variables"));
              [$se.variables[]?.name]; [$de.variables[]?.name]; true),
            (if ($se | has("variables")) and ($de | has("variables")) then
              common([$se.variables[].name]; [$de.variables[].name])[] as $n
              | t($p + ".variables.value." + $n; true; true;
                  value_of($se.variables; $n); value_of($de.variables; $n); false)
            else empty end),
            t($p + ".secrets.names"; ($se | has("secrets")); ($de | has("secrets"));
              $se.secrets; $de.secrets; true)
          else empty end))
    ]
  | map(.item as $i | if (.sk and .dk) | not then
          (if $unknown_ev | has($i) then . + {class: "unknown-with-evidence", evidence: $unknown_ev[$i]}
           else . + {class: "unknown"} end)
        elif .s == .d then . + {class: "match"}
        elif $intentional | has($i) then . + {class: "intentional", exception: $intentional[$i]}
        else . + {class: "difference"} end)
  | map(if .show and (.class == "difference" or .class == "intentional")
        then . + {source: .s, target: .d} else . end | del(.s, .d, .sk, .dk, .show)) as $items
  | ($required - ($manual | keys)) as $missing
  | ([$manual | to_entries[] | select(.value.status == "remediation-pending") | "manual." + .key]
     + [$items[] | select(.class == "unknown-with-evidence" and .evidence.status == "remediation-pending")
       | .item]) as $pending
  | {
      source: $S.identity, target: $D.identity, generated_at_utc: (now | todateiso8601),
      matches: [$items[] | select(.class == "match") | .item],
      differences: [$items[] | select(.class == "difference")],
      intentional_differences: [$items[] | select(.class == "intentional")],
      unknown_unresolved: [$items[] | select(.class == "unknown") | .item],
      unknown_with_evidence: [$items[] | select(.class == "unknown-with-evidence")],
      manual_checks: $manual,
      missing_manual_categories: $missing,
      remediation_pending: $pending,
      unused_exceptions: {
        intentional_differences: (($intentional | keys) - [$items[] | select(.class == "intentional") | .item]),
        unknown_evidence: (($unknown_ev | keys) - [$items[] | select(.class == "unknown-with-evidence") | .item])
      },
      not_compared: [
        "secret values (the API never returns them)",
        "environment reviewer identities, custom protection rule app configuration, and tag rules beyond typed patterns",
        "branch protection, repository/organization/enterprise rulesets, and bypass actors",
        "team and user permissions, organization policies, and runner groups",
        "webhook secrets, GitHub Apps, OAuth apps, and deploy keys",
        "OIDC subject claims and cloud trust policies",
        "Dependabot and Codespaces secrets, security products, and LFS payloads",
        "issues, pull requests, discussions, projects, releases, packages, Pages, and audit data"
      ]
    }
  | .exit_code = (if (.differences | length) > 0 or (.unknown_unresolved | length) > 0 or
      ($missing | length) > 0 or ($pending | length) > 0 then 1 else 0 end)')

printf '%s\n' "$REPORT_JSON" >"$REPORT.tmp.$$"
mv "$REPORT.tmp.$$" "$REPORT"
summary() { jq -r "$1" <<<"$REPORT_JSON"; }
printf 'Configuration parity: %s -> %s\n' "$SRC_ID" "$DST_ID"
printf 'Matches: %s\n' "$(summary '.matches | length')"
printf 'Differences: %s\n' "$(summary '[.differences[].item] | join(", ")')"
printf 'Intentional differences: %s\n' "$(summary '[.intentional_differences[].item] | join(", ")')"
printf 'Unknown without evidence: %s\n' "$(summary '.unknown_unresolved | join(", ")')"
printf 'Missing manual categories: %s\n' "$(summary '.missing_manual_categories | join(", ")')"
printf 'Remediation pending: %s\n' "$(summary '.remediation_pending | join(", ")')"
printf 'Unused exceptions: %s\n' \
  "$(summary '[.unused_exceptions[][]] | join(", ")')"
printf 'Report: %s\n' "$REPORT"
exit "$(summary '.exit_code')"
