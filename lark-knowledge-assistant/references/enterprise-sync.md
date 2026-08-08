# Enterprise employee-edit review and approval

Use this workflow when employees edit enterprise Wiki Docx documents directly in Feishu. Employee edits are working revisions. The enterprise index and assistant retrieval treat only an explicitly approved revision as canonical.

## Permission model

- Share only the enterprise Wiki space with employees according to company policy. Keep the personal Wiki private.
- Keep the enterprise index Base read-only for ordinary employees when possible.
- Grant index-write access only to the designated synchronizer identity and tightly controlled administrators. Do not edit canonical index records manually while approvals are running.
- Restrict the governance Base and the private instance JSON to the owner, administrators, and the synchronizer.
- The synchronizer never changes Wiki members, Base permissions, or employee document content.
- Run exactly one active synchronizer host for each private instance. Do not copy one instance configuration to a second active machine: the local operating-system lock cannot coordinate across hosts, and the Base record-upsert API has no atomic compare-and-swap precondition.

## Commands

Scan Wiki history and update the private local review queue without mutating Feishu:

`python scripts/sync_enterprise.py scan --json`

List pending revisions:

`python scripts/sync_enterprise.py list --status pending --json`

Approve one exact revision after reviewing its title, summary, node token, revision ID, SHA-256 content fingerprint, and knowledge type:

`python scripts/sync_enterprise.py approve --node-token <node> --revision-id <revision> --content-hash <sha256> --knowledge-type <type> --confirm-approve --json`

`--knowledge-type` must be one of the options in `bootstrap-schema.json`. It is mandatory for a new document. For an existing canonical record, omitting it preserves the current valid type; specifying it is an explicit reclassification decision.

Reject one exact revision without changing the canonical index:

`python scripts/sync_enterprise.py reject --node-token <node> --revision-id <revision> --content-hash <sha256> --reason <reason> --confirm-reject --json`

The legacy `apply --confirm-sync` command is deliberately disabled because it published the latest detected revision without binding approval to exact content.

## Detection and review queue

1. Verify that the active Feishu `open_id` matches the private instance `owner_open_id`.
2. Traverse descendants of the eight enterprise domain-category nodes with complete Wiki pagination.
3. List every available Docx history revision with `docs +history-list`, including pagination, and include the current revision when history has not listed it.
4. Fetch each candidate with `docs +fetch --revision-id`, compute a SHA-256 content fingerprint, and reject any response whose returned revision differs from the requested revision.
5. Compare candidates with the approved `文档版本` and `内容指纹` in the enterprise index. The latest revision has no special authority.
6. Store one private review item per `文档节点 + 文档版本 + 内容指纹`. Store only metadata, safe summary, and keywords; never store the full document body or credentials in the private instance JSON.
7. Preserve pending and rejected revisions across later scans. A new edit must not replace or delete an earlier review item.
8. Fail closed when one document exposes more than 500 history revisions in one scan or the private queue reaches 5,000 items. Automatically prune only approved or rejected reviews older than 90 days; never prune pending reviews.

## Approval and concurrency

1. Approval must name the exact node token, revision ID, full content fingerprint, and supported knowledge type. Treat the type as part of the approval decision and idempotency key.
2. Re-fetch that historical revision and recompute its fingerprint immediately before approval.
3. Compare the current index record ID, approved revision, approved fingerprint, and knowledge type with the baseline captured during detection. If any value drifted, stop and require a new scan.
4. Re-read the index again immediately before its mutation. If it changed during approval, stop the stale write.
5. Write one idempotent `员工编辑同步` ledger operation, update the canonical index to the selected revision and type, and verify the stored revision, fingerprint, knowledge type, and operation ID by read-back.
6. Only after the index and ledger succeed may the local review item become `approved`. Rejection changes only the local decision and leaves the canonical index unchanged.
7. After approving one revision, retain all other pending revisions. They may be approved or rejected separately.
8. If the remote ledger is already complete but the process stopped before saving local state, the next identical approval reconciles the local review only after the ledger and canonical index agree exactly.

## Retrieval rule

- Enterprise retrieval must fetch the exact approved `文档版本` from the index, not the latest Wiki working revision.
- The ordinary Wiki link may display a newer employee draft to a human. The assistant must therefore use revision-aware fetching for canonical answers.
- If the approved historical revision cannot be read, fail closed and report that the approved source is unavailable; never substitute the latest revision.

## Safety behavior

- Never edit, overwrite, revert, move, copy, or delete the employee's Wiki document.
- Block review-queue and index writes when credential-like content is detected. Report only safe metadata.
- Treat a missing source as a reportable condition, not proof of deletion. Do not hide, archive, or mark it source-deleted automatically.
- Stop when required fields are missing, history pagination is incomplete, a requested historical revision cannot be fetched, or the private instance is not `ready`.
- Cap a scan at 1,000 nodes by default; raise `--max-nodes` only after reviewing the expected space size.

## Scheduling

An administrator may schedule `scan` at an appropriate interval. Polling frequency does not decide correctness: history enumeration preserves revisions that occur between scans, and only explicit approval changes the canonical index. Every CLI command takes a non-blocking operating-system lock on the private instance; an overlapping scan, approval, rejection, or list command fails with an instance-busy error and should be retried later. This lock is local to one host, so the single-host and single-writer permission rules above are part of the correctness boundary.

Real-time event subscriptions are optional. Polling plus complete history pagination remains the recovery path.

## Schema compatibility

This workflow uses private-state schema version 4 and the existing enterprise index fields `文档节点`, `文档版本`, `内容指纹`, `同步状态`, `最近同步时间`, and `最近修改人`. The review queue is stored under `enterprise_sync.reviews`, so no additional Feishu Base or table is required.
