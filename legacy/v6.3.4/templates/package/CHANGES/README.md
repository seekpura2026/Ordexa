# CHANGES/ — OpenSpec-style change lifecycle (optional execution layer)

A package can be built and verified with no active change. When `delta.mode=CHANGE`,
add one folder per change; `onepack verify` then requires at least one active change.

```
CHANGES/
  <change-id>/                 kebab-case, e.g. add-booking
    proposal.md                ## Why / ## What Changes / ## Impact
    design.md                  optional technical decisions
    tasks.md                   ## 1. ... + "- [ ] 1.1 ..." checklists
    verification.md            requirement→implementation/test/evidence rows
    specs/<capability>/spec.md  delta: ADDED / MODIFIED / REMOVED / RENAMED Requirements
  specs/<capability>/spec.md    merge target for archive (text-level)
  archive/<date>-<change-id>/   archive keeps history
```

Validate / merge:

```bash
python3 -I scripts/changes_check.py validate --root .
python3 -I scripts/changes_check.py verify   --root . --change add-booking
python3 -I scripts/changes_check.py archive  --root . --change add-booking
python3 -I scripts/changes_check.py archive  --root . --change add-booking --specs CURRENT_SPEC
```

Delta format (OpenSpec-compatible):

```markdown
## ADDED Requirements

### Requirement: Reserve a slot

The system SHALL allow one reservation and MUST reject double booking.

#### Scenario: Successful reservation

- **WHEN** a slot is free
- **THEN** the reservation succeeds
```

Rules enforced by `changes_check.py`: kebab-case IDs; proposal sections; at least one
delta; ADDED/MODIFIED need `### Requirement:` + `#### Scenario:` + SHALL/MUST;
REMOVED needs requirement names; RENAMED needs FROM/TO pairs; tasks need numbered
checklist items.

This is not a package-stage gate and does not prove implementation or tests. It is
the change layer; START/Task/acceptance remain the package layer.
