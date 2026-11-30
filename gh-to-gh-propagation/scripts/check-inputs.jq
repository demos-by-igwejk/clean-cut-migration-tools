# Report every missing or invalid value in migration inputs without modifying the run.
# Run with jq -e: prints "inputs complete", or one "field: problem" line per finding
# to stderr and exits 1. An empty file produces no output, so jq -e exits nonzero.
def at($field): try getpath($field | split(".")) catch null;
def one_of($values): . as $value | $values | any(. == $value);
def text:
  if . == null or (type == "string" and (test("\\S") | not)) then "required"
  elif type != "string" then "expected a string"
  elif test("[[:cntrl:]]") then "expected single-line text"
  elif test("^\\s*<[^<>]*>\\s*$") then "replace the placeholder"
  else empty end;
def optional_text: if . == null or . == "" then empty else text end;
def identity: text // (if test("[<>]") then "remove < and >, which Git drops from identities" else empty end);
def branch: text // (if startswith("-") then "must not start with -" else empty end);
def matches($pattern; $problem): text // (if test($pattern) then empty else $problem end);
def enum($values): if one_of($values) then empty else "expected one of: \($values | join(", "))" end;
def boolean: if type == "boolean" then empty else "expected true or false" end;
def full_ref: if . == null or . == "" or (type == "string" and startswith("refs/")) then optional_text
  else "expected blank or a full ref such as refs/heads/integration" end;
def check($field; problems): at($field) | problems | "\($field): \(.)";
def filled($field): at($field) | type == "string" and test("\\S");
def same($a; $b): filled($a) and filled($b) and (at($a) | ascii_downcase) == (at($b) | ascii_downcase);
def graph_branches:
  check("branches.default"; branch),
  (at("branches.mappings")
   | if type != "array" or length == 0 then "branches.mappings: expected at least one branch mapping"
     else . as $m
       | (to_entries[] | .key as $i | .value
          | if type != "object" then "branches.mappings[\($i)]: expected an object"
            else (.target | branch | "branches.mappings[\($i)].target: \(.)"),
                 (.source_ref | full_ref | "branches.mappings[\($i)].source_ref: \(.)") end),
         ([$m[] | objects | .target | strings | select(length > 0)] as $names
          | ($names | unique[]) as $n
          | if ([$names[] | select(. == $n)] | length) > 1 then "branches.mappings: duplicate target \($n)"
            elif any($names[]; startswith($n + "/")) then "branches.mappings: target \($n) is a directory prefix"
            else empty end)
     end),
  (at("branches.default") as $d
   | if filled("branches.default") and (at("branches.mappings") | type == "array") and
        (any(.branches.mappings[] | objects; .target == $d) | not)
     then "branches.default: must be a selected target" else empty end);

if type != "object" then "inputs: expected a JSON object\n" | halt_error(1) else . end
| . as $root
| (if .schema == "clean-cut-migration-inputs/v1"
   then ["main", "maintenance", "source_main_ref", "source_maintenance_ref"]
   else ["base", "development", "source_base_ref", "source_development_ref"] end
   | map("branches." + .)) as [$base, $development, $base_ref, $development_ref]
| [
    (if .schema | one_of(["clean-cut-migration-inputs/v1", "clean-cut-migration-inputs/v2", "clean-cut-migration-inputs/v3"]) then empty
     else "schema: expected clean-cut-migration-inputs/v3" end),
    check("mode"; enum(["rehearsal", "production"])),
    (("source", "target") as $side
     | check("\($side).host"; matches("^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*$";
         "expected a host name such as github.com")),
       check("\($side).repository"; matches("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"; "expected OWNER/REPO"))),
    (if same("source.host"; "target.host") and same("source.repository"; "target.repository")
     then "target.repository: must not be the source repository" else empty end),
    check("target.create_if_missing"; boolean),
    check("target.visibility"; enum(["private", "internal", "public"])),
    (if .schema == "clean-cut-migration-inputs/v3" then graph_branches else
    check($base; branch),
    check($development; branch),
    (at($base) as $b | at($development) as $d
     | if (filled($base) and filled($development)) | not then empty
       elif $b == $d then "\($development): must differ from \($base)"
       elif ($b | startswith($d + "/")) or ($d | startswith($b + "/"))
       then "\($development): neither branch may be a directory prefix of the other"
       else empty end),
    check($base_ref; full_ref),
    check($development_ref; full_ref) end),
    (("source", "target") as $side
     | check("api_versions.\($side)"; matches("^[0-9]{4}-[0-9]{2}-[0-9]{2}$"; "expected a date such as 2026-03-10"))),
    check("operator"; text),
    check("approval_reference"; text),
    check("commit_identity.name"; identity),
    check("commit_identity.email"; identity // matches("^[^@\\s]+@[^@\\s]+$"; "expected an email address")),
    check("signing.required"; boolean),
    check("signing.key_reference"; optional_text),
    (if at("signing.required") != true and filled("signing.key_reference")
     then "signing.key_reference: set signing.required to true or leave this blank" else empty end),
    check("max_push_bytes"; if type == "number" and . > 0 and . == floor then empty
      else "expected a positive whole number of bytes" end),
    check("size_acceptance.metric"; optional_text),
    check("size_acceptance.threshold";
      if . == null or . == "" then empty
      elif type == "number" and . > 0 and . == floor then empty
      elif type == "string" then text
      else "expected a positive whole number of bytes or a non-empty criterion" end),
    check("exceptions_file"; text),
    check("archive_source_after_acceptance"; boolean),
    check("rehearsal_evidence_reference"; if $root.mode == "production" then text else optional_text end)
  ]
| if length == 0 then "inputs complete" else map(. + "\n") | add | halt_error(1) end
