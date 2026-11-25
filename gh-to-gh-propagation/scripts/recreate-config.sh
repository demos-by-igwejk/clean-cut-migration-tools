#!/usr/bin/env bash
# Inventory repository configuration and recreate a bounded subset on another repository.
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/runtime.sh"

usage() {
  cat <<'USAGE'
Usage: recreate-config.sh --source OWNER/REPO --target OWNER/REPO \
  [--source-host HOST] [--target-host HOST] [--apply]

Default: inventory and dry run. --apply requires typing the exact confirmation
"SOURCE_HOST/OWNER/REPO -> TARGET_HOST/OWNER/REPO" (lowercase, as printed).
Hosts default to $GH_HOST or github.com; for GHE.com use SUBDOMAIN.ghe.com.
API versions: SOURCE_GH_API_VERSION and TARGET_GH_API_VERSION, else GH_API_VERSION,
else 2026-03-10.

Copied: selected repository settings, topics (replaced), repository Actions variables
(created or updated), and missing environments with their wait timer, deployment
branch and tag policies, and environment variables. Existing target environments,
matched ignoring ASCII case, are never written. Environments whose source has
required reviewers, other unhandled rules, custom deployment protection rules,
unreadable custom rules, or a non-ASCII name with no matching target environment
block --apply before any write; create those by hand in the target, then rerun.
Secret values are never read. Variable values are read only to copy them and are
never printed or logged.
Exit codes: 0 dry run or successful apply; 1 API or runtime failure, refused target
(archived, archived state unknown, or same repository as the source), confirmation
mismatch, or blocked plan; 2 invalid arguments, missing gh or jq, or failed gh
authentication.
USAGE
}

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage_error() { printf 'ERROR: %s\n' "$*" >&2; usage >&2; exit 2; }
log() { printf '[%s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*"; }

SOURCE=""
TARGET=""
SOURCE_HOST=""
TARGET_HOST=""
APPLY=0
while (($#)); do
  case "$1" in
    --source|--target|--source-host|--target-host)
      (($# >= 2)) || usage_error "$1 requires a value"
      case "$1" in
        --source) SOURCE=$2 ;;
        --target) TARGET=$2 ;;
        --source-host) SOURCE_HOST=$2 ;;
        --target-host) TARGET_HOST=$2 ;;
      esac
      shift 2 ;;
    --apply) APPLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage_error "unknown argument: $1" ;;
  esac
done
SOURCE_HOST=${SOURCE_HOST:-${GH_HOST:-github.com}}
TARGET_HOST=${TARGET_HOST:-${GH_HOST:-github.com}}
[[ "$SOURCE" =~ ^[^/]+/[^/]+$ && "$TARGET" =~ ^[^/]+/[^/]+$ ]] ||
  usage_error "source and target must be OWNER/REPO identifiers"
command -v gh >/dev/null || usage_error "gh is required"
command -v jq >/dev/null || usage_error "jq is required"
gh auth status --hostname "$SOURCE_HOST" >/dev/null 2>&1 ||
  usage_error "gh is not authenticated to $SOURCE_HOST (gh auth login --hostname $SOURCE_HOST)"
gh auth status --hostname "$TARGET_HOST" >/dev/null 2>&1 ||
  usage_error "gh is not authenticated to $TARGET_HOST (gh auth login --hostname $TARGET_HOST)"
trap 'rc=$?; printf "ERROR: command failed (exit %s, line %s).\n" "$rc" "$LINENO" >&2; exit 1' ERR

SOURCE_API_VERSION=${SOURCE_GH_API_VERSION:-${GH_API_VERSION:-2026-03-10}}
TARGET_API_VERSION=${TARGET_GH_API_VERSION:-${GH_API_VERSION:-2026-03-10}}
src() { gh api --hostname "$SOURCE_HOST" -H "X-GitHub-Api-Version: $SOURCE_API_VERSION" "$@"; }
tgt() { gh api --hostname "$TARGET_HOST" -H "X-GitHub-Api-Version: $TARGET_API_VERSION" "$@"; }
# pages SIDE URL KEY: concatenate the KEY array from every paginated response page.
pages() {
  "$1" --paginate --slurp "$2" | jq -ce --arg k "$3" '
    if type == "array" and all(.[]; type == "object" and (.[$k] | type == "array"))
    then [.[] | .[$k][]] else error("response page is missing its \($k) array") end'
}
# optional CMD...: print the command output, or null when the endpoint is unavailable.
optional() {
  local out
  if out=$("$@" 2>/dev/null); then printf '%s\n' "$out"; else printf 'null\n'; fi
}
uri() { jq -rn --arg v "$1" '$v | @uri'; }

SOURCE_REPO=$(src "repos/$SOURCE")
TARGET_REPO=$(tgt "repos/$TARGET")
identity() { jq -r '.html_url // empty | ascii_downcase | sub("^[a-z]+://"; "")' <<<"$1"; }
SOURCE_ID=$(identity "$SOURCE_REPO")
TARGET_ID=$(identity "$TARGET_REPO")
[[ -n "$SOURCE_ID" && -n "$TARGET_ID" ]] || fail "could not resolve both repositories"
[[ "$SOURCE_ID" != "$TARGET_ID" ]] || fail "source and target resolve to the same repository"
[[ "$(jq -r '.archived' <<<"$TARGET_REPO")" == "false" ]] ||
  fail "target repository is archived or its state is unknown"

SETTING_FIELDS='["description","homepage","has_issues","has_projects","has_wiki",
  "has_discussions","allow_merge_commit","allow_squash_merge","allow_rebase_merge",
  "allow_auto_merge","delete_branch_on_merge","allow_update_branch",
  "web_commit_signoff_required","squash_merge_commit_title","squash_merge_commit_message",
  "merge_commit_title","merge_commit_message"]'
SETTINGS=$(jq -c --argjson f "$SETTING_FIELDS" '. as $r | reduce $f[] as $k ({};
  if ($k == "description" or $k == "homepage") and ($r | has($k)) then . + {($k): ($r[$k] // "")}
  elif $r[$k] != null then . + {($k): $r[$k]} else . end)' <<<"$SOURCE_REPO")
SETTINGS_UNKNOWN=$(jq -c --argjson f "$SETTING_FIELDS" \
  '$f - keys | map("repository." + .)' <<<"$SETTINGS")
TOPICS=$(src "repos/$SOURCE/topics" | jq -ce '
  if (.names | type == "array") then .names else error("topics response lacks names") end')
VARIABLES=$(pages src "repos/$SOURCE/actions/variables?per_page=30" variables | jq -ce '
  map(if has("name") and has("value") then {name, value}
    else error("variable is missing name or value") end)')
ENV_NAMES=$(pages src "repos/$SOURCE/environments?per_page=100" environments | jq -ce '
  map(if has("name") then .name else error("environment is missing name") end)')

ENVIRONMENT_CONFIGS='[]'
while IFS= read -r ENV_NAME; do
  [[ -n "$ENV_NAME" ]] || continue
  ENC=$(uri "$ENV_NAME")
  ENV_CONFIG=$(src "repos/$SOURCE/environments/$ENC")
  jq -e '(.protection_rules | type == "array") and has("deployment_branch_policy") and
    all(.protection_rules[]; has("type"))' <<<"$ENV_CONFIG" >/dev/null ||
    fail "environment '$ENV_NAME' response lacks protection-rule or deployment-policy data"
  WAIT_TIMER=$(jq -ce '
    [.protection_rules[] | select(.type == "wait_timer") |
      if has("wait_timer") then .wait_timer else error("wait_timer rule lacks wait_timer") end]
    | if length > 1 then error("multiple wait_timer rules") elif length == 1 then .[0]
      else 0 end' <<<"$ENV_CONFIG")
  BRANCH_POLICY=$(jq -c '.deployment_branch_policy' <<<"$ENV_CONFIG")
  PATTERNS='[]'
  if [[ "$BRANCH_POLICY" != "null" ]]; then
    jq -e 'type == "object" and (.protected_branches | type == "boolean") and
      (.custom_branch_policies | type == "boolean") and
      (.protected_branches != .custom_branch_policies)' <<<"$BRANCH_POLICY" >/dev/null ||
      fail "environment '$ENV_NAME' has an incomplete deployment_branch_policy"
    if [[ "$(jq -r '.custom_branch_policies' <<<"$BRANCH_POLICY")" == "true" ]]; then
      PATTERNS=$(pages src "repos/$SOURCE/environments/$ENC/deployment-branch-policies?per_page=100" \
        branch_policies | jq -ce '
        map(if (.name | type == "string" and length > 0) and (.type == "branch" or .type == "tag")
          then {name, type} else error("deployment policy has a missing or unsupported type") end)
        | unique | sort_by(.name, .type)')
    fi
  fi
  if jq -e 'any(.protection_rules[]; .type == "branch_policy")' <<<"$ENV_CONFIG" >/dev/null &&
    [[ "$BRANCH_POLICY" == "null" ]]; then
    fail "environment '$ENV_NAME' has a branch_policy rule without deployment policy data"
  fi
  UNHANDLED=$(jq -c '[.protection_rules[] | select(.type != "wait_timer" and .type != "branch_policy")
    | .type] | unique' <<<"$ENV_CONFIG")
  CUSTOM=$(optional src "repos/$SOURCE/environments/$ENC/deployment_protection_rules" | jq -c '
    if type == "object" and (.custom_deployment_protection_rules | type == "array") and
       (.total_count | type == "number") and
       .total_count == (.custom_deployment_protection_rules | length)
    then {status: "known", rules: ([.custom_deployment_protection_rules[]
      | {app: (.app.slug // "unknown"), enabled}] | sort_by(.app))}
    else {status: "unknown", rules: []} end')
  ENV_VARIABLES=$(pages src "repos/$SOURCE/environments/$ENC/variables?per_page=30" variables |
    jq -ce 'map(if has("name") and has("value") then {name, value}
      else error("environment variable is missing name or value") end) | sort_by(.name)')
  ENV_SECRETS=$(optional pages src "repos/$SOURCE/environments/$ENC/secrets?per_page=100" secrets |
    jq -c 'if type == "array" then map(.name) | unique else "unavailable" end')
  ENVIRONMENT_CONFIGS=$(printf '%s\n' "$ENVIRONMENT_CONFIGS" "$WAIT_TIMER" "$BRANCH_POLICY" \
    "$PATTERNS" "$UNHANDLED" "$CUSTOM" "$ENV_VARIABLES" "$ENV_SECRETS" |
    jq -cs --arg name "$ENV_NAME" '
    .[0] as $old | .[1] as $wait | .[2] as $policy | .[3] as $patterns |
    .[4] as $unhandled | .[5] as $custom | .[6] as $variables | .[7] as $secrets |
    $old + [{name: $name, wait_timer: $wait, deployment_branch_policy: $policy,
      deployment_branch_patterns: $patterns, unhandled_protection_rule_types: $unhandled,
      custom_protection_rules: $custom, variables: $variables, secret_names: $secrets}]')
done < <(jq -r '.[]' <<<"$ENV_NAMES")

target_environments() {
  pages tgt "repos/$TARGET/environments?per_page=100" environments |
    jq -ce 'map(if (.name | type == "string" and length > 0) then .name
      else error("target environment lacks a valid name") end)'
}
build_environment_plan() {
  printf '%s\n' "$ENVIRONMENT_CONFIGS" "$1" | jq -cs '
    .[0] as $source | .[1] as $target |
    ($target | map({key: ascii_downcase, value: .}) | from_entries) as $t
    | [$source[] | . as $e | ($e.name | ascii_downcase) as $k | $e + {
        target_name: ($t[$k] // null),
        action: (if $t[$k] != null then "preserve-existing-no-write"
          elif ($e.name | explode | any(. > 127)) then "blocked-non-ascii-name"
          elif ($e.unhandled_protection_rule_types | length) > 0 then "blocked-unsupported-protection"
          elif $e.custom_protection_rules.status != "known" then "blocked-custom-rules-unknown"
          elif ($e.custom_protection_rules.rules | length) > 0 then "blocked-custom-protection-rules"
          else "create" end)}]'
}
TARGET_ENVIRONMENTS=$(target_environments) || fail "cannot list target environments; no changes made"
ENVIRONMENT_PLAN=$(build_environment_plan "$TARGET_ENVIRONMENTS")

SECRET_NAMES=$(pages src "repos/$SOURCE/actions/secrets?per_page=100" secrets |
  jq -c 'map(.name) | unique')
ORG_VARIABLE_NAMES=$(optional pages src "repos/$SOURCE/actions/organization-variables?per_page=30" \
  variables | jq -c 'if type == "array" then map(.name) | unique else "unavailable" end')
ORG_SECRET_NAMES=$(optional pages src "repos/$SOURCE/actions/organization-secrets?per_page=100" \
  secrets | jq -c 'if type == "array" then map(.name) | unique else "unavailable" end')
WEBHOOKS=$(optional src --paginate --slurp "repos/$SOURCE/hooks?per_page=100" |
  jq -c 'if type == "array" then map(length) | add // 0 else "unavailable" end')
RULESETS=$(optional src --paginate --slurp "repos/$SOURCE/rulesets?per_page=100&includes_parents=true" |
  jq -c 'if type == "array" then add // [] | {repository: map(select(.source_type == "Repository")) | length,
    inherited: map(select(.source_type != "Repository")) | length} else "unavailable" end')
TARGET_ACTIONS=$(optional tgt "repos/$TARGET/actions/permissions" |
  jq -r 'if type == "object" and has("enabled") then .enabled else "unknown" end')

INVENTORY=$(printf '%s\n' "$SETTINGS" "$SETTINGS_UNKNOWN" "$TOPICS" "$VARIABLES" \
  "$ENVIRONMENT_PLAN" "$SECRET_NAMES" "$ORG_VARIABLE_NAMES" "$ORG_SECRET_NAMES" "$WEBHOOKS" "$RULESETS" |
  jq -s --arg source "$SOURCE_ID" --arg target "$TARGET_ID" --arg actions "$TARGET_ACTIONS" '
  .[0] as $settings | .[1] as $unknown | .[2] as $topics | .[3] as $variables |
  .[4] as $plan | .[5] as $secrets | .[6] as $org_vars | .[7] as $org_secrets |
  .[8] as $hooks | .[9] as $rulesets | {
    source_repository: $source, target_repository: $target,
    supported: {
      repository_settings: $settings, unknown_settings: $unknown, topics: $topics,
      actions_variable_names: [$variables[].name],
      environments: [$plan[] | {name, target_name, action, wait_timer, deployment_branch_policy,
        deployment_branch_patterns, unhandled_protection_rule_types, custom_protection_rules,
        variable_names: [.variables[].name]}]
    },
    manual_or_unsupported: {
      secret_names_only: $secrets,
      environment_secret_names: [$plan[] | {name, secret_names}],
      organization_variable_names_visible_to_source: $org_vars,
      organization_secret_names_visible_to_source: $org_secrets,
      secret_values: "not retrievable; recreate securely",
      repository_webhook_count: $hooks, rulesets: $rulesets,
      target_actions_enabled: $actions,
      other_categories: ["branch protection and rulesets", "team and user grants",
        "environment reviewers, custom protection rules, and secrets", "deploy keys",
        "GitHub Apps", "OIDC cloud trust", "organization and enterprise policies",
        "Dependabot and Codespaces secrets", "security settings"]
    }}')
printf 'Configuration inventory (variable and secret values omitted):\n%s\n' "$INVENTORY"
log "Source: $SOURCE_ID (API $SOURCE_API_VERSION)"
log "Target: $TARGET_ID (API $TARGET_API_VERSION)"
[[ "$TARGET_ACTIONS" == "false" ]] ||
  log "WARN: target Actions enabled=$TARGET_ACTIONS. A workflow that references a missing environment creates it without protection rules, and this script then preserves it. Keep Actions disabled until parity passes."
BLOCKED=$(jq -c '[.[] | select(.action | startswith("blocked")) | {name, action}]' <<<"$ENVIRONMENT_PLAN")
[[ "$BLOCKED" == "[]" ]] || log "Blocked environments (create manually, then rerun): $BLOCKED"

if ((APPLY == 0)); then
  log "DRY RUN: no changes made. Re-run with --apply after reviewing the inventory."
  exit 0
fi

printf 'This will change supported configuration on %s using %s as source.\n' "$TARGET_ID" "$SOURCE_ID"
printf 'Type exactly "%s -> %s" to continue: ' "$SOURCE_ID" "$TARGET_ID"
CONFIRM=""
IFS= read -r CONFIRM || true
[[ "$CONFIRM" == "$SOURCE_ID -> $TARGET_ID" ]] || fail "confirmation did not match; no changes made"

TARGET_ENVIRONMENTS=$(target_environments) || fail "cannot recheck target environments; no changes made"
ENVIRONMENT_PLAN=$(build_environment_plan "$TARGET_ENVIRONMENTS")
BLOCKED=$(jq -c '[.[] | select(.action | startswith("blocked")) | {name, action}]' <<<"$ENVIRONMENT_PLAN")
[[ "$BLOCKED" == "[]" ]] || fail "blocked environments; no changes made: $BLOCKED"

if [[ "$SETTINGS" != "{}" ]]; then
  tgt --method PATCH "repos/$TARGET" --input - <<<"$SETTINGS" >/dev/null
  log "Updated repository settings: $(jq -r 'keys | join(", ")' <<<"$SETTINGS")."
fi
tgt --method PUT "repos/$TARGET/topics" --input - \
  <<<"$(jq -c '{names: .}' <<<"$TOPICS")" >/dev/null
log "Replaced target topics with the source topic list."

TARGET_VARIABLES=$(pages tgt "repos/$TARGET/actions/variables?per_page=30" variables |
  jq -c 'map(.name | ascii_upcase)')
while IFS= read -r ROW; do
  [[ -n "$ROW" ]] || continue
  NAME=$(jq -r '.name' <<<"$ROW")
  if jq -e --arg n "$NAME" 'index($n | ascii_upcase) != null' <<<"$TARGET_VARIABLES" >/dev/null; then
    jq -c '{value}' <<<"$ROW" |
      tgt --method PATCH "repos/$TARGET/actions/variables/$(uri "$NAME")" --input - >/dev/null
  else
    jq -c '{name, value}' <<<"$ROW" |
      tgt --method POST "repos/$TARGET/actions/variables" --input - >/dev/null
  fi
done < <(jq -c '.[]' <<<"$VARIABLES")
log "Created or updated $(jq 'length' <<<"$VARIABLES") repository variable(s); values not logged."

while IFS= read -r ROW; do
  [[ -n "$ROW" ]] || continue
  ENV_NAME=$(jq -r '.name' <<<"$ROW")
  ENV_ACTION=$(jq -r '.action' <<<"$ROW")
  if [[ "$ENV_ACTION" == "preserve-existing-no-write" ]]; then
    log "Preserved existing target environment '$(jq -r '.target_name' <<<"$ROW")' for source '$ENV_NAME' without writing."
    continue
  fi
  [[ "$ENV_ACTION" == "create" ]] || fail "unexpected environment action '$ENV_ACTION' for '$ENV_NAME'"
  TARGET_ENVIRONMENTS=$(target_environments) ||
    fail "cannot recheck target environments before creating '$ENV_NAME'; no environment write attempted"
  MATCHES=$(jq -ce --arg n "$ENV_NAME" \
    'map(select(ascii_downcase == ($n | ascii_downcase)))' <<<"$TARGET_ENVIRONMENTS") ||
    fail "cannot match target environment '$ENV_NAME'; no environment write attempted"
  if [[ "$MATCHES" != "[]" ]]; then
    log "Target environment matching '$ENV_NAME' appeared during apply; preserving it without writing."
    continue
  fi
  ENC=$(uri "$ENV_NAME")
  jq -c '{wait_timer} + (if .deployment_branch_policy == null then {}
    else {deployment_branch_policy} end)' <<<"$ROW" |
    tgt --method PUT "repos/$TARGET/environments/$ENC" --input - >/dev/null
  while IFS= read -r PATTERN; do
    [[ -n "$PATTERN" ]] || continue
    RESULT=$(tgt --method POST "repos/$TARGET/environments/$ENC/deployment-branch-policies" \
      --input - <<<"$PATTERN")
    printf '%s\n' "$PATTERN" "$RESULT" |
      jq -es '.[0] as $want | .[1] | .name == $want.name and .type == $want.type' >/dev/null ||
      fail "target did not confirm a typed policy for '$ENV_NAME'; keep deployments disabled and reconcile"
  done < <(jq -c '.deployment_branch_patterns[]' <<<"$ROW")
  while IFS= read -r VARIABLE; do
    [[ -n "$VARIABLE" ]] || continue
    tgt --method POST "repos/$TARGET/environments/$ENC/variables" --input - \
      <<<"$VARIABLE" >/dev/null
  done < <(jq -c '.variables[] | {name, value}' <<<"$ROW")
  log "Created environment '$ENV_NAME' with $(jq '.variables | length' <<<"$ROW") variable(s); secrets and reviewers are manual."
done < <(jq -c '.[]' <<<"$ENVIRONMENT_PLAN")

log "Completed supported changes. Run validate-config-parity.sh and finish every manual item."
