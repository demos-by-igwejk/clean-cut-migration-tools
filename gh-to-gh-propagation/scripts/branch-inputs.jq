# Normalize new and recorded inputs without modifying the run.
def name: if type == "string" and length > 0 then . else error("branch name required") end;
def source_ref($branch):
  if . == null or . == "" then "refs/heads/" + $branch
  elif type == "string" and startswith("refs/") then .
  else error("expected a full source ref")
  end;
(
  if .schema == "clean-cut-migration-inputs/v2" then
    .branches | {base, development, source_base_ref, source_development_ref}
  elif .schema == "clean-cut-migration-inputs/v1" then
    .branches | {base: .main, development: .maintenance,
      source_base_ref: .source_main_ref, source_development_ref: .source_maintenance_ref}
  else error("unsupported migration inputs schema") end
) | (.base |= name) | (.development |= name)
| if .base == .development then error("branch names must differ") else . end
| .base as $base | .development as $development
| .source_base_ref |= source_ref($base)
| .source_development_ref |= source_ref($development)
