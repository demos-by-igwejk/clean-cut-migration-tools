# Normalize new and recorded inputs without modifying the run.
def name: if type == "string" and length > 0 then . else error("branch name required") end;
def source_ref($branch):
  if . == null or . == "" then "refs/heads/" + $branch
  elif type == "string" and startswith("refs/") then .
  else error("expected a full source ref")
  end;
def legacy:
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
| .source_development_ref |= source_ref($development);

if .schema == "clean-cut-migration-inputs/v3" then
  .branches | (.default |= name)
  | if (.mappings | type != "array" or length == 0) then error("at least one branch mapping required") else . end
  | .mappings |= map((.target | name) as $target | {target: $target, source_ref: (.source_ref | source_ref($target))})
  | .default as $default | [.mappings[].target] as $targets
  | if ($targets | index($default)) == null then error("default must be a selected target")
    elif ($targets | unique | length) != ($targets | length) then error("duplicate target branch")
    else {default, mappings} end
elif $ARGS.named.layout == "graph" then
  legacy | {default: .base, mappings: [
    {target: .base, source_ref: .source_base_ref},
    {target: .development, source_ref: .source_development_ref}]}
else legacy end
