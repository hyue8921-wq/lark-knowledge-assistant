# Knowledge operations policy

## Contents

1. Identifier generation and concurrency
2. Durable write ledger and recovery
3. Structured fact, provenance, and temporal fields
4. Customer relationship history
5. Full-index retrieval at scale
6. Batch ingestion
7. Attachments and multimedia
8. Deletion, forgetting, and retention
9. Periodic maintenance
10. Unified operation report

## 1. Identifier generation and concurrency

- Generate new identifiers only with `scripts/new_id.py`:
  - event: `python scripts/new_id.py --kind event`
  - operation: `python scripts/new_id.py --kind operation`
  - batch: `python scripts/new_id.py --kind batch`
- New event IDs use `EVT-<26-character ULID>`. New operation and batch IDs use the corresponding `OP-` and `BATCH-` prefixes.
- Preserve every existing legacy `EVT-YYYYMMDD-HHMMSS[-NN]` value. Never reformat an existing identifier.
- ULID randomness prevents practical concurrent collisions; still search the structured ID fields before writing. If a generated value already exists, discard it and generate another.
- Re-read the target Docx revision and Base record immediately before an update. If either changed after the initial read, stop the stale write, fetch the new state, merge only non-conflicting intended changes, and retry at most twice.
- Never resolve conflicting concurrent edits with last-write-wins. If two changes affect the same fact differently, preserve both evidence paths and send the conflict to the unclassified inbox.
- Execute writes to the same Base table serially. Respect the Base batch limit of 200 records and retry `1254291` only after a read-back check and short backoff.

## 2. Durable write ledger and recovery

- Use the configured `知识写入日志` table for every canonical create, update, merge, correction, inbox resolution, customer-relation change, batch import, delete workflow, and maintenance repair.
- Before the first external mutation, create or reuse one ledger record with:
  - generated `操作编号`;
  - deterministic `幂等键` derived from operation type, scope, event ID or business key, target document, and normalized intended change;
  - event and batch IDs when applicable;
  - operation type, target scope, stage `准备`, start time, and a non-sensitive request summary.
- Search the ledger by `幂等键` before starting. If an `已完成` operation already represents the same intent, verify its targets and report `未重复写入`. If an incomplete operation exists, resume it instead of creating a second operation.
- Update the ledger after each verified stage:
  1. `准备`
  2. `文档已写`
  3. `索引已写`
  4. `已完成`
- Store only resource tokens, record IDs, concise masked summaries, and errors. Never copy credentials, complete customer content, contracts, identity numbers, or other sensitive source data into the ledger.
- If document and index verification diverge, set `待修复`, record the successful side and exact missing side, and stop blind retries.
- On every new write-capable task, search for relevant `待修复`, `文档已写`, or `索引已写` operations before creating new resources for the same event or business key.
- Mark a ledger record `已取消` only when no external mutation occurred or when the user explicitly cancels the unresolved operation. Never use cancellation to conceal a partial write.

## 3. Structured fact, provenance, and temporal fields

- Populate structured fields on all new event rows and on updated rows when evidence supports them. A blank legacy field means `尚未结构化`, not a default confirmed or current value.
- Use `事实状态` as an event-level conservative aggregate:
  - `存在冲突` if credible claims conflict;
  - otherwise `推测判断` or `第三方信息` when the event's decision-relevant claim has that status;
  - `用户陈述` for an unverified direct user statement;
  - `已确认事实` only when primary evidence supports the material claim;
  - `待补充` when evidence is insufficient.
- If one document contains claims with different statuses, preserve claim-level status beside each claim in the document and set the index aggregate to the least-settled decision-relevant status. Never flatten a mixed document to `已确认事实`.
- Populate `信息来源` with a concise source identity, not a credential or full private message. Preserve the original readable source link inside the canonical document when safe.
- `陈述时间` is when the source made the statement. `事件时间` is when the occurrence happened. Do not substitute record creation time for either unless explicitly equivalent.
- `生效时间` and `失效时间` describe applicability. `最后确认时间` records the latest actual verification, not the write time.
- Use `时效状态` as `当前有效`, `历史记录`, `已被替代`, `有效期未知`, or `存在冲突`. Populate `替代记录` with the superseding event ID, record ID, or source link when applicable.
- Current-state queries must exclude `隐藏`, `待删除`, `源已删除`, `历史记录`, and `已被替代` unless the user asks for them.

## 4. Customer relationship history

- Treat each customer-ownership row as one relationship period, not as an eternal identity mapping.
- Allow more than one simultaneously active row when a person legitimately has multiple relationships, such as both an enterprise customer and a personal-business customer. Do not collapse them.
- On a relationship change, preserve the previous row, set its `失效时间`, clear `当前有效`, and set status `已结束`; then create a new row with `生效时间`, `当前有效=true`, relationship event ID, and operation ID.
- Existing rows without effective dates are legacy mappings. Treat status `有效` as provisionally current but report the date as unknown until verified.
- Resolve customer identity independently from relationship period. Reuse `客户唯一标识` for the same person or organization relationship subject, but never use it as an event ID.
- Conflicting ownership evidence must create or update an inbox conflict and must not terminate an existing relationship automatically.

## 5. Full-index retrieval at scale

- Use Base cloud-side filtering and sorting whenever the query can express them. Do not pull one page and call it a full search.
- For unfiltered semantic candidate collection, request up to 200 records per page and continue by the returned pagination mechanism until `has_more=false`.
- Search exact event ID and stable business keys first; then title, summary, keywords, aliases, organization, source, fact status, temporal status, publication status, retention status, and link health.
- Deduplicate by record ID, event ID, canonical document link, and business key before ranking.
- Rank deterministically in this order: correct scope; exact stable key; entity match; current applicability; fact status; source authority; link health; semantic relevance; most recent applicable confirmation.
- Fetch at most the top 20 candidate source documents initially. Expand in batches only when the answer remains ambiguous. Never claim completeness while any relevant page or candidate set remains unread.
- State the cutoff and incompleteness when a service limit, timeout, or inaccessible source prevents a complete result.

## 6. Batch ingestion

- Assign one batch ID and one parent ledger entry before processing a bulk paste, file set, or import.
- Parse source material into independent source items, then classify and deduplicate each item before mutation.
- Process at most 50 knowledge items per logical checkpoint and at most 200 Base record mutations per API batch. Execute batches serially.
- Give every item a stable idempotency key and record its result as created, updated, merged, skipped, sent to inbox, or failed.
- Continue after item-level failures only when they cannot cause duplicates, privacy exposure, or wrong routing. Stop the batch on schema drift, identity ambiguity affecting multiple items, credential leakage, or unverifiable writes.
- Resume from ledger checkpoints; do not restart completed items.
- Report batch totals, checkpoint count, successes, skips, inbox items, failures, partial writes, and repair operations.

## 7. Attachments and multimedia

- Preserve the original file in its existing controlled Feishu location when possible. Store a concise extracted summary plus a source link instead of copying binary content into documents or Base cells.
- Route spreadsheets to the appropriate Sheets or file-reading capability, recordings and meeting media to Minutes or transcription capability, images and screenshots to visual extraction, and contracts or PDFs to document/PDF extraction before classification.
- Record source type, filename, source link, extraction time, and extraction limitations in the canonical document. Do not claim text was verified when OCR or transcription was incomplete.
- Apply credential exclusion and sensitive-data minimization to extracted text before any write.
- Do not automatically upload, copy, move, delete, or change permissions on source files. Those actions require explicit confirmation under the safety rules.
- A missing or unreadable attachment must not be replaced with an invented summary. Keep the index unconfirmed and report the access problem.

## 8. Deletion, forgetting, and retention

- Interpret `忘记`, `删除`, `不要再显示`, and `撤回` as distinct intents; ask for clarification when the intended scope is not explicit.
- `隐藏` removes an item from ordinary current queries but preserves the source and audit trail.
- `待删除` records an approved deletion request before destructive action. It is not proof that a source was deleted.
- `源已删除` may be set only after read-back confirms the source is unavailable because the authorized deletion succeeded.
- Separate four targets: canonical document content, canonical index row, original source file, and operation ledger. Never infer that deleting one authorizes deleting the others.
- Destructive deletion always requires explicit confirmation naming the exact targets. Permission changes and bulk deletion require separate confirmation.
- Preserve a minimal non-sensitive tombstone and ledger audit when legally and operationally permitted, containing IDs, deletion time, scope, and reason but not deleted content.
- Do not invent retention periods. If no organizational or legal policy is configured, keep `保留` and report that no expiry policy exists.

## 9. Periodic maintenance

- Maintenance is read-only by default. A maintenance run may identify stale links, unstructured legacy rows, unresolved inbox items, duplicate candidates, expired knowledge, inconsistent event IDs, and incomplete ledger operations.
- Suggested cadence is monthly, but do not create an automation unless the user explicitly requests one.
- Automatic mode does not authorize bulk repair. Routine targeted repair may proceed only when one exact item and intended result are unambiguous; bulk migrations and destructive cleanup require confirmation.
- Produce a maintenance report with counts, affected record IDs or safe links, recommended action, and whether each item is read-only evidence or an authorized repair.

## 10. Unified operation report

- For a single operation, report: operation ID, mode, operation type, scope/category, event ID when applicable, document result, index result, verification result, inbox result, sensitive-data handling, and remaining repair need.
- For multiple items, add totals for source items, resulting events, created, updated, merged, skipped, inbox, failed, and partial success.
- Never echo excluded credentials or unmasked sensitive values in a report.
- Distinguish `未写入`, `未重复写入`, `部分成功`, `已完成`, and `待修复` precisely.
