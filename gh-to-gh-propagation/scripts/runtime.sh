#!/usr/bin/env bash
# Shared runtime for the scripts and the operator's Bash session.
MIGRATION_SCRIPTS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

case "$OSTYPE" in
  msys*|cygwin*)
    jq() { command jq --binary "$@"; }
    ;;
esac

migration_python() {
  local python=${MIGRATION_PYTHON:-python3}
  case "$OSTYPE" in
    msys*|cygwin*)
      if [[ "$python" == *[\\/]* ]]; then python=$(cygpath -u "$python") || return; fi
      ;;
  esac
  "$python" "$@"
}

migration_path() {
  migration_python "$MIGRATION_SCRIPTS/runtime.py" path "$@"
}

migration_private_dir() {
  migration_python "$MIGRATION_SCRIPTS/runtime.py" private-dir "$@"
}

migration_check_private_dir() {
  migration_python "$MIGRATION_SCRIPTS/runtime.py" check-private-dir "$@"
}

migration_mktemp() {
  migration_python "$MIGRATION_SCRIPTS/runtime.py" temp-dir
}

migration_check_refs() {
  migration_python "$MIGRATION_SCRIPTS/runtime.py" check-refs "$@"
}
