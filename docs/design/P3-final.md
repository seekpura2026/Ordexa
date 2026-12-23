# P3-final1 design: Gherkin test specs, YAML features and guard-negative observation O12

- Base: `ordexa-p3-final1` from `929622c` (merged P3-importers2); budget: core non-blank lines
  **15,940** ≤ 15,950 target (P3 cap 16,000, fails above 16,200); commands unchanged (15), block
  rules unchanged (23).
- Delivered: `ordexa/gherkin.py` + `importers.py` dispatch, YAML additions in `ordexa/openapi.py`,
  O12 in `ordexa/verify.py` plus `docs/rules.p1.json`/`tools/build_rules.py`/`rules.json`,
  `help/verify.md`/`help/intake.md`/README updates, tests `tests/test_p3_gherkin.py`,
  `tests/test_p3_yaml_features.py`, `tests/test_guards_observation.py` and CI entries.

## 1. Gherkin `.feature` test-spec importer

Detailed design and block shape: `docs/design/P3-importers.md` §13. Summary:

- `.feature` → importer `"testspec"`, UTF-8 text (BOM ignored), never modifies input; malformed
  content is I02 with physical line and leaves the registry untouched.
- English keywords: `Feature:`, `Rule:`, `Background:`, `Scenario:`/`Example:`,
  `Scenario Outline:`/`Scenario Template:`, `Examples:`/`Scenarios:`, steps
  `Given`/`When`/`Then`/`And`/`But`/`*`, tags `@tag`, docstrings (`"""` or ```), step tables and
  Examples tables; `#` comments and blank lines ignored outside docstrings.
- Each Feature with scenarios gets one synthetic heading (`intake.hash8("testspec\n" + title)`,
  no path/line dependency, so move/rename under the same alias keeps IDs); each Scenario/Outline
  is one `kind: "paragraph"` block whose `text` preserves the original scenario slice and whose
  `fields` are `title`/`tags`/`rule`/`steps`. A leading scenario-name or tag ID becomes `ident`
  (`ident_kind: "scenario"`), anchored through `intake._identity`; text/fields/ident are redacted;
  E05/coverage/exclusions/intake blocks work normally.
- Background steps are accepted and not copied into scenario blocks; Outline requires exactly one
  Examples block with a header plus at least one data row; placeholders are not expanded.
- Errors I02 with line: empty source, no Feature/no Scenario, step before Scenario/Feature,
  Scenario/Rule/Background before Feature, unclosed docstring, docstring/table without a step,
  Examples outside Outline/duplicate/missing/ragged/empty, malformed table, dangling tags,
  unexpected lines in Scenario/Background.

## 2. YAML anchors, merge keys, core tags and multiple documents

Detailed behavior: `docs/design/P3-importers.md` §10.2/§10.8. Summary:

- Anchors `&name` / aliases `*name` on scalars, mappings, sequences, block/flow values; alias
  resolution deep-copies; duplicate anchor in a document and unknown alias are I02 with line;
  anchors reset per document (aliases never cross `---`).
- Merge key `<<`: mapping or sequence of mappings (block or flow); explicit keys override merged
  keys regardless of order; earlier aliases in a sequence win over later ones; values deep-copied;
  non-mapping or non-mapping item I02; duplicate `<<` I02; duplicate explicit keys still I02.
- Core tags `!!str`/`!!int`/`!!float`/`!!bool`/`!!null`/`!!map`/`!!seq` convert/validate; invalid
  target type I02; unknown tags remain unsupported I02.
- `yaml_load_all(rel, text)` returns the document list (`[]` for empty/comment-only);
  `yaml_load` keeps single-document behavior (multiple documents I02). Empty documents
  (`---` with nothing before next marker/EOF) I02 with line. `openapi.parse` with multiple YAML
  docs requires every doc to be a mapping, merges top-level keys in order, and fails I02 on
  duplicate top-level keys (naming both docs/lines), non-mapping docs (doc/line), or empty docs.
  Single-doc behavior, `openapi.json_is_openapi` and JSON behavior are unchanged.
- Still unsupported I02: explicit `?` keys, `- -` same-line nested sequences, `%` directives,
  inline `--- {...}`, multi-line plain/quoted/flow scalars, unknown tags.

## 3. Observation O12 (guard negative hints; non-blocking)

- `verify.observations(ctx)` adds `Finding("O12", req["_loc"], ..., "observe")` for each active
  requirement (not withdrawn, not deferred) where **all** of these hold:
  1. it owns at least one active scenario (no scenarios yet = not planned, so no hint);
  2. none of its active scenarios has `negative: true`;
  3. its `statement` matches the access-control/permission wording regex (case-insensitive):
     `权限|角色|仅…可/能|不可|禁止|拒绝|访问控制|越权|仅限|管理员|授权|鉴权` or English word-bounded
     `authoriz*|permission*|forbidden|deny/denies/denied|unauthorized/unauthorised|access control|role(s)`.
- One finding per requirement, even with many non-negative scenarios. Ordinary wording such as
  “用户可以创建笔记” / “can create” does not match; the pattern deliberately requires permission/denial
  terms and does not trigger on plain “可以”. No role × action matrix exists, so this is a
  conservative actionable observation (message contains “建议为权限/拒绝路径补负例场景（guard
  negative）”), never blocking and never counted as a block rule.
- Catalogue: `docs/rules.p1.json` gains the Chinese O12 entry; `tools/build_rules.py` gains
  `EN["O12"]` and the test link; `python3 tools/build_rules.py` regenerates `rules.json`
  (`level: "observe"`, 23 block rules unchanged); `ordexa help O12` prints title/check/fix/help.
  `help/verify.md` lists O12 within the 1,200-token cap.
- Tests `tests/test_guards_observation.py`: O12 fires once for Chinese permission wording with
  multiple non-negative scenarios and verify exits 0; negative:true suppresses; ordinary
  requirement suppresses; no-scenario/deferred/withdrawn suppress; English keywords each trigger
  once; `help O12`, rules.json level/23-block count and docs/rules.p1.json entries checked.
