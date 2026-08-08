# Bootstrap and private instance configuration

Use this workflow only when the private instance status is not `ready`, when the user asks to initialize a new installation, or when a previous initialization is incomplete.

## Runtime prerequisites

- Python 3.10 or newer.
- A configured `lark-cli` executable; this release was validated with `lark-cli 1.0.84`. If the executable is not on `PATH`, set `LARK_CLI_PATH`.
- A Feishu user who can authorize the `docs` and `drive` business domains and create Wiki/Base resources in the target tenant.
- `lark-shared` is recommended for authentication orchestration but is not required; the exact standalone split flow is documented below.

## Safety boundary

- Run `python scripts/bootstrap.py status --json` before using instance-bound resources.
- Treat `not_configured`, `planned`, `provisioning`, and `repair_required` as fail-closed states: do not perform ordinary knowledge writes.
- `plan` creates only a local private state file. It does not call Feishu.
- `auth-check` is read-only for Feishu resources, but it updates the local private state and permanently binds the first verified `open_id` as this instance's owner.
- The first verified login binds an immutable `owner_open_id`. Every later authentication must match it; never transfer a private instance by overwriting the owner.
- `apply` creates Wiki spaces, Wiki nodes, Bases, tables, and fields in the currently authenticated user's Feishu account. Run it only after that user explicitly approves the exact resource plan.
- Never read, adopt, or write the publisher's resources, another user's resources, or identifiers found in the repository or Git history.
- Never add the generated instance JSON to Git. It contains resource identifiers but no credentials.
- Never store access tokens, app secrets, cookies, or device codes in the instance JSON.

## Private configuration path

Resolution order:

1. explicit `--config`;
2. `LARK_KNOWLEDGE_ASSISTANT_CONFIG`;
3. `$CODEX_HOME/state/lark-knowledge-assistant/instance.json`;
4. `~/.codex/state/lark-knowledge-assistant/instance.json`.

The private file is outside the installed Skill directory so Skill upgrades cannot overwrite it.

## First-run workflow

1. Generate the deterministic resource plan:

   `python scripts/bootstrap.py plan --prefix "Codex" --json`

2. Show the planned Wiki spaces, all sixteen semantic domain-category titles, their numbered `wiki_title` values, eight personal summary rows, Bases, tables, field counts, and authorization domains to the user.
3. Check user authentication:

   `python scripts/bootstrap.py auth-check --json`

4. If authentication is missing, prefer `lark-shared` split-flow authentication when available. Otherwise complete this standalone split flow:
   1. Run `lark-cli auth login --domain docs --domain drive --no-wait --json`.
   2. Extract `verification_url` and `device_code` from the JSON. Treat both as private ephemeral values; never store them in the instance JSON or Git.
   3. Generate a QR code with `lark-cli auth qrcode <verification_url> --output "feishu-auth.png"`. Show the unchanged URL, QR code, requested domains, and the scopes displayed by Feishu. Stop if the authorization page requests unexpected access.
   4. End the current turn and ask the user to return after authorizing. Do not start blocking polling before the user can see the URL.
   5. After the user confirms completion in a later turn, run `lark-cli auth login --device-code <device_code>` yourself. Success requires exit code 0; then run `lark-cli auth status --json --verify` and require `verified=true` for the user identity.
   6. If the device code expired, start a new split flow. Never reuse an expired URL or device code.
5. After the user explicitly approves creation, execute:

   `python scripts/bootstrap.py apply --confirm-create --json`

6. If interrupted, run the same apply command again. The state file records every completed resource and adopts only exact names containing the installation's unique suffix. Recovery performs bounded read retries before issuing another create request so transient visibility delays do not create duplicates.
7. `apply` must read the root Wiki nodes back and compare the managed node-token sequence with the manifest sequence. A successful creation response is not proof of sidebar order.
8. Verify the result with live read-back:

   `python scripts/bootstrap.py validate --live --json`

9. Keep capture mode `manual` until the user explicitly changes it after initialization.

## Recovery

- `CLI_NOT_FOUND`: install/configure `lark-cli`, or set `LARK_CLI_PATH` to its executable, then retry. Do not proceed to resource creation without a verified user login.
- `repair_required`: read `last_error`; rerun apply after fixing authentication, permission, or transient failures.
- `WIKI_CATEGORY_ORDER_MISMATCH`: do not report installation success. Show the exact `actual` and `expected` numbered directory sequences from `last_error`. With explicit user confirmation, use the authenticated Feishu browser UI to drag only the eight managed root category nodes into `1` through `8` order; preserve every child node and leave unrelated root nodes in place. Then rerun `apply --confirm-create --json` and `validate --live --json`. If browser control is unavailable, give the user the exact manual drag order and keep status `repair_required` until a later live read-back passes.
- `AUTH_IDENTITY_MISMATCH`: stop. Restore the originally bound Feishu login or initialize a separate private instance; never rewrite `owner_open_id`.
- Manifest digest mismatch: stop. The resource schema changed and needs an explicit migration; do not create another instance silently.
- Multiple exact-name matches: stop and ask for manual inspection. Do not guess which resource to adopt.
- A resource from another private state, user, or instance suffix is never a recovery candidate.
- A resource ID already present in the private state is never recreated during resume.
- Exact-name recovery searches run only after a checkpoint shows that creation was attempted but its returned ID was not saved.
- A create response is checkpointed immediately with an atomic file replacement.

## Ready-state contract

A ready instance contains:

- two Wiki spaces and sixteen domain-category Docx nodes whose sidebar titles are numbered `1｜…` through `8｜…` and whose live root-node token order matches the manifest;
- personal and enterprise index Bases with their complete field schemas and read-back field IDs;
- eight fixed personal category summary rows;
- one governance Base with inbox, ownership, and ledger tables and read-back field IDs;
- `capture_mode=manual`;
- `resource_owner=authenticated_user` and `binding_policy=private_state_only`;
- an immutable `owner_open_id` matching the last verified user identity;
- no credentials in the private configuration.

The ordinary query/save workflows may begin only after status reports `ready`.
