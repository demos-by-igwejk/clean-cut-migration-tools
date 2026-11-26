# Require an owner-approved size metric and threshold immediately before construction.
def problem($field; $message): "\($field): \($message)";
def nonempty_text: type == "string" and test("\\S") and (test("[[:cntrl:]]") | not);

if type != "object" then
  "inputs: expected a JSON object\n" | halt_error(1)
else
  [
    (if (.size_acceptance.metric | nonempty_text) then empty
     else problem("size_acceptance.metric"; "required before construction") end),
    (if ((.size_acceptance.threshold | type) == "number"
          and .size_acceptance.threshold > 0
          and .size_acceptance.threshold == (.size_acceptance.threshold | floor))
        or (.size_acceptance.threshold | nonempty_text)
     then empty
     else problem("size_acceptance.threshold"; "required before construction; use positive bytes or a non-empty criterion") end)
  ]
  | if length == 0 then "size acceptance complete"
    else map(. + "\n") | add | halt_error(1) end
end
