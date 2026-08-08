# Quality gates

## Contents

1. Local Phase A
2. Live schema verification
3. Sandbox acceptance
4. Release gate

## 1. Local Phase A

Run after every policy, schema, script, or packaging change:

```text
python scripts/run_phase_a.py
```

Pass requires:

- the deterministic contract validator passes every check;
- all unit tests pass, including 10,000 generated ULIDs with no collision;
- every local JSON artifact parses as UTF-8 JSON;
- the official Skill Creator `quick_validate.py` reports `Skill is valid!`.

On Windows, set `PYTHONUTF8=1` when invoking the official validator because that validator reads files using the process default encoding.

Local Phase A proves packaging and policy consistency only. It does not prove current Feishu schemas, permissions, network behavior, or write correctness.

## 2. Live schema verification

Use `lark-cli --as user` and perform read-only checks against every Base, table, and Wiki node recorded in the ready private instance JSON. Compare live field names, field types, select options, and required Wiki nodes with `references/bootstrap-schema.json`; compare returned IDs with the same private instance JSON. Require the verified user `open_id` to match its immutable `owner_open_id`. Record the check time without copying tenant identifiers into the distributable Skill. Treat older JSON snapshots in the project root as historical evidence, not as proof of the current cloud schema.

Fail when identity is not `user`, a configured resource is unreadable, a field ID or type differs, or a canonical destination cannot be distinguished from a sandbox.

## 3. Sandbox acceptance

Require explicit authorization for the specific test run before creating or mutating any sandbox resource. Execute every case in `references/acceptance-test-plan.md` with synthetic data. For each case, record:

- case ID and disposition;
- operation, event, batch, document, table, and record identifiers when applicable;
- pre-write evidence, mutation result, and read-back evidence;
- confirmation that canonical resources remained unchanged;
- defects, partial writes, and repair state.

Do not award a pass from an expected response alone. Every mutation case requires read-back evidence.

## 4. Release gate

Release only when all of the following are true:

- local Phase A passes from a clean checkout;
- live schemas match the configuration;
- every acceptance case has evidence and a pass/fail result;
- the sandbox manifest and report both record the SHA-256 digest of the exact acceptance plan they executed;
- no unresolved high-severity privacy, duplication, routing, or recovery defect remains;
- canonical indexes contain no synthetic test artifact;
- the test-resource manifest is complete;
- installation and invocation are verified in a fresh Codex task;
- the repository has a committed, recoverable version baseline.
