# Runtime configuration contract

This distributable Skill contains no Feishu tenant identifiers. Every installation must create and bind resources owned by the currently authenticated Feishu user. The private instance JSON returned by `python scripts/bootstrap.py status --json` is the only authoritative runtime configuration.

## Capture mode

- Bootstrap default: `manual`.
- Read the active value from `capture_mode` in the private instance JSON.
- If the private instance is missing, unreadable, not `ready`, or has an unsupported mode, fail closed to manual behavior and perform no automatic write.

## Personal

- Read the personal Wiki space, category nodes, summary records, personal index Base, table, and field identifiers from `resources.wiki_spaces.personal` and `resources.bases.personal_index` in the same private instance JSON.
- Read the allowed personal categories from `references/bootstrap-schema.json`.

## Enterprise

- Read the enterprise Wiki space, category nodes, enterprise index Base, table, and field identifiers from `resources.wiki_spaces.enterprise` and `resources.bases.enterprise_index` in the same private instance JSON.
- Read the allowed enterprise categories from `references/bootstrap-schema.json`.
- Read employee-edit review state from `enterprise_sync.reviews`. This private local queue stores version metadata and decisions, never credentials or full document bodies. Use `references/enterprise-sync.md` and require schema version 4 before approving Wiki revisions into the enterprise index.

## Unclassified inbox

Read the inbox table and field identifiers from `resources.bases.governance.tables.inbox` in the private instance JSON.

## Customer ownership map

Read the ownership table and field identifiers from `resources.bases.governance.tables.ownership` in the private instance JSON.

## Operation ledger

Read the operation-ledger table and field identifiers from `resources.bases.governance.tables.ledger` in the private instance JSON. Governance fields such as `事件编号`, `事实状态`, `时效状态`, `信息来源`, `生效时间`, `失效时间`, `最后确认时间`, `替代记录`, `保留状态`, `操作编号`, `幂等键`, and `批次编号` are declared in `references/bootstrap-schema.json`.

## Retrieval guardrail

- Use only IDs recorded under one private instance whose `resource_owner` is `authenticated_user`, `binding_policy` is `private_state_only`, and status is `ready`.
- Require the current verified `open_id` to match the immutable `owner_open_id` established by the first successful authentication.
- Run `python scripts/bootstrap.py auth-check --json` before every instance-bound read or write; status alone does not prove the active Feishu identity.
- Require every managed Wiki space and Base name to end with the same suffix derived from that instance's `instance_id`.
- Never fall back to an identifier found in the repository, Git history, a README, a prompt, another user's state file, or a previously installed copy.
- Never adopt a pre-existing resource unless recovery is resuming the same private instance and the exact resource name contains that instance's unique suffix.
- Never merge two private instance files. If ownership or binding is ambiguous, stop with `repair_required` and ask the user to select or reinitialize their own instance.

## Private state and credentials

- Resolve the private state through `--config`, `LARK_KNOWLEDGE_ASSISTANT_CONFIG`, `$CODEX_HOME/state/lark-knowledge-assistant/instance.json`, or `~/.codex/state/lark-knowledge-assistant/instance.json`, in that order.
- Keep the private state outside the Skill directory and out of Git.
- Store resource identifiers and the authenticated user's non-secret immutable `owner_open_id` only. Never store access tokens, refresh tokens, app secrets, passwords, device codes, verification URLs, or cookies.
