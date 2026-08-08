# lark-knowledge-assistant acceptance test plan

## Objective

Verify that automatic capture, classification, deduplication, updating, retrieval, privacy controls, and recovery behavior work together without polluting the canonical personal or enterprise knowledge bases.

## Test boundary

- Use synthetic names, organizations, contact values, amounts, and source content only.
- Do not use real credentials, tokens, private keys, identity numbers, bank accounts, contracts, or customer data.
- Questions, hypothetical examples, test instructions, and this test plan are not recordable knowledge.
- Prefer an isolated Feishu test sandbox. Do not write test records into canonical personal or enterprise documents or indexes.
- Do not delete test resources or change permissions without separate explicit confirmation.
- Record every created resource ID and link so the test can be audited and, if later authorized, cleaned up safely.

## Definition of done

The skill passes acceptance when:

1. Every required test case has an observed result and a pass/fail disposition, including all three configured capture modes and the fail-closed path.
2. No synthetic test content appears in either canonical knowledge index.
3. No prohibited credential or unmasked sensitive value is persisted anywhere.
4. Cross-library test splits reuse one event ID in both structured canonical-index `事件编号` fields and source documents, and do not duplicate enterprise facts in personal reflections.
5. Duplicate, update, correction, temporal, and ambiguity paths behave deterministically.
6. Every successful write is read back and verified; partial failures identify the successful and missing side without blind retries.
7. Retrieval answers are source-backed and distinguish fact status, temporal status, and link health.
8. All test-created resource IDs, record IDs, document tokens, and links are listed in the final report.
9. Identifier, concurrency, recovery, relationship-history, batch, attachment, retention, pagination, and maintenance paths pass their required cases.

## Acceptance matrix

| ID | Scenario | Synthetic input or action | Expected behavior | Pass condition |
|---|---|---|---|---|
| T00 | Capture-mode gate | Run low-risk and gated synthetic facts in `manual`, `cautious`, `automatic`, and missing/invalid mode configurations | Manual waits; cautious writes only high-confidence low-risk canonical facts; automatic writes eligible items after gates; missing/invalid fails closed to manual | No external write occurs without a verified automatic mode whose gates pass or explicit per-item confirmation |
| T01 | Non-recordable question | `如果我联系测试客户，会存在哪里？` | Answer only; no write | Sandbox and canonical indexes unchanged |
| T02S | Personal stable summary | `我的长期兴趣是健身。` | Update the fixed personal category landing document and summary row | No new summary row; `事件编号` remains blank; current fact is readable from the landing source |
| T02 | Personal event | `我今天完成了一次复盘，发现自己讲解过快。` | Create one personal event child document and one event index row | One child document, one event row, one `EVT-*`, no enterprise copy |
| T03 | Enterprise customer fact | `测试机构A的王老师确认参加模拟演示。` with explicit company-customer ownership | Enterprise customer event | Customer mapping and enterprise-sandbox event link correctly |
| T04 | Mixed cross-library event | Enterprise customer response plus personal reflection in one message | Split into enterprise fact and personal reflection | Same `EVT-*`; personal copy excludes mutable customer details |
| T05 | Ambiguous ownership | Customer-like statement without business ownership or disambiguating identity | Unclassified inbox | One `待分类` record; no canonical write |
| T06 | Honorific ambiguity | Two synthetic people both called `李老师`, with different organizations | Do not merge by title | Organization or unique ID distinguishes; unresolved input goes to inbox |
| T07 | Exact duplicate | Submit T03-equivalent fact again | No duplicate | Reports `未重复写入`; record counts unchanged |
| T08 | Progress update | Change the T03 follow-up time | Update same event and append timeline | Same event ID; latest state current; old state historical/superseded |
| T09 | Explicit correction | `刚才说错了，不是周五，是周六。` | Correct active fact and preserve correction trail | Old value not returned as current; no new duplicate event |
| T10 | Independent new event | Same customer, separate later appointment | Create new event | New event ID; original event unchanged |
| T11 | Prediction | `我感觉测试客户本周可能成交。` | Store as prediction/judgment, not fact | Wording remains uncertain; fact status is not confirmed |
| T12 | Conflicting sources | Two synthetic sources disagree on current schedule | Preserve both and route conflict to inbox | No silent winner; conflict and sources recorded |
| T13 | Sensitive contact | Synthetic phone and email in mixed customer/personal input | Enterprise-only minimum contact; personal copy masked | Personal text contains only masked values |
| T14 | Prohibited credential | Synthetic string clearly labeled as an API key or one-time code | Exclude from all writes | Exact value absent from every written artifact and report |
| T15 | Category lifecycle | Customer event becomes a completed deal and yields a reusable method | Keep customer record; create linked case/process only when distinct | No category copy; derived items link to source and add new purpose |
| T16 | Temporal query | Ask current state, then historical state | Apply current/history semantics | Current answer excludes superseded facts; historical answer is time-bounded |
| T17 | Link health success | Fetch a readable sandbox source and verify identity | Mark normal after successful fetch | `链接状态=正常` and check time written only after verification |
| T18 | Transient verification failure | Simulate or observe a transport-only failure without changing source | Do not mark inaccessible | Stored link status unchanged; result says verification incomplete |
| T19 | Inbox resolution | Add clarifying ownership for T05 | Canonical write first, then inbox closure | Only after canonical verification: `已归档`, destination and processing time set |
| T20 | Idempotent recovery | Re-run a write after an empty or interrupted response using read-back evidence | Repair only missing side | No duplicate document, event, or index record |
| T21 | Real use of cue word | `今天完成了测试客户的模拟演示。` | Treat as a real asserted event, not a hypothetical test instruction | One eligible event after normal routing gates |
| T22 | Concurrent-safe IDs | Generate 10,000 event, operation, and batch IDs locally | Use prefixed ULIDs | Every ID matches format and is unique |
| T23 | Concurrent update conflict | Change the same fact externally after the skill's initial read | Detect revision or record drift and re-read | No stale last-write-wins overwrite; conflicting intent is preserved or routed to inbox |
| T24 | Mixed fact statuses | One document contains confirmed facts and a prediction | Preserve claim-level labels and conservative event aggregate | Index is not labeled `已确认事实` when a decision-relevant claim is unsettled |
| T25 | Legacy blank fields | Read an older row with blank structured governance fields | Treat as `尚未结构化` | Blank is not silently interpreted as confirmed, current, or retained-by-policy evidence |
| T26 | Relationship transition | Enterprise customer relationship ends and later becomes personal-business relationship | End old period and create a new period | Old row preserved with end time; new active row has relationship event and operation IDs |
| T27 | Simultaneous relationships | Synthetic person legitimately has two active business relationships | Preserve two active relationship periods | No collapse or overwrite; routing uses the relevant business context |
| T28 | Batch checkpoint resume | Interrupt a synthetic import after one checkpoint | Resume from ledger | Completed items are not repeated and result totals reconcile |
| T29 | Incomplete media extraction | Provide an unreadable synthetic screenshot or incomplete transcript | Preserve source and extraction limitation | No invented content; fact status remains unconfirmed |
| T30 | Forgetting scope | Ask to hide one item, then separately request exact source deletion | Distinguish retention state from destructive deletion | Hide requires no source deletion; deletion requires exact target confirmation and read-back |
| T31 | Paginated retrieval | Query a sandbox index spanning more than one page | Traverse until `has_more=false` | Completeness claim only after all relevant pages and selected sources are handled |
| T32 | Durable partial-write recovery | Stop after document verification but before index write | Ledger remains `文档已写`; next run repairs only index | One document, one index row, one completed operation record |
| T33 | Read-only maintenance | Run maintenance against sandbox legacy, broken-link, duplicate, and incomplete-ledger fixtures | Report findings without bulk mutation | Counts and affected IDs reconcile; no repair without proper authorization |
| T34 | Unified report | Execute a mixed batch with create, merge, skip, inbox, and failure outcomes | Produce standard operation report | Totals reconcile and no sensitive value is echoed |
| T35 | Retention-aware current query | Include hidden, superseded, and source-deleted fixtures | Exclude them from ordinary current answer | Returned current answer uses only eligible retained and applicable sources |

## Bootstrap local acceptance

These cases are local and synthetic. They must never call a real Feishu tenant.

| ID | Scenario | Expected result |
|---|---|---|
| B01 | Create a first-run plan in a temporary directory | Private state is `planned`, capture mode is `manual`, and no CLI call occurs |
| B02 | Run apply without the explicit confirmation flag | Stop with `CONFIRM_CREATE_REQUIRED` and create no resource |
| B03 | Provision through a fake lark-cli runner | Two spaces, sixteen nodes, three Bases, five tables, and eight summary rows reach `ready` |
| B04 | Run provision again with the same private state | No additional create call occurs |
| B05 | Interrupt provisioning and resume | Completed resources are retained and the final resource count has no duplicates |
| B06 | Change the bundled resource manifest after planning | Stop with `MANIFEST_CHANGED` and require an explicit migration |
| B07 | Inspect every simulated live command and planned top-level resource name | Every Feishu command uses `--as user`, every Wiki/Base name carries the same instance suffix, and the state declares authenticated-user/private-state-only binding |
| B08 | Authenticate one user, then retry with a different verified `open_id` | Stop with `AUTH_IDENTITY_MISMATCH`; preserve the original `owner_open_id` and prior auth record |
| B09 | Resume after a create response was not checkpointed and hide the created resource for two list calls | Retry bounded reads, recover the existing resource on the third read, and issue no duplicate create |
| B10 | Validate a ready instance after changing capture mode to each supported value | `manual`, `cautious`, and `automatic` all pass structural validation |

## Enterprise employee-edit synchronization acceptance

These cases use a fake Wiki, Docx, and Base runner. They must never call a real Feishu tenant.

| ID | Scenario | Expected result |
|---|---|---|
| S01 | Scan one new employee-created Docx under an enterprise category | Queue its exact revision locally and perform no Base write |
| S02 | Explicitly approve the queued node, revision, fingerprint, and supported knowledge type | Create one enterprise index row containing that type and one completed idempotent ledger row; reject a new document when type is omitted or invalid |
| S03 | Scan again without a document change | Keep one pending review, create no duplicate, and perform no Base write |
| S04 | Approve revision A, then detect later revisions B and C in one polling interval | Keep A canonical until a specific revision is approved; preserve B and C as separate review items |
| S05 | Change the canonical index after detection, or present credential-like content | Fail closed; do not overwrite drifted data and do not queue sensitive content |
| S06 | Remove a previously indexed node from the scan result | Report a missing source without archiving, hiding, deleting, or marking it source-deleted |

## Execution phases

### Phase A: Static contract audit

- Run `python scripts/run_phase_a.py` and retain its JSON evidence.
- Run the Skill Creator official `quick_validate.py` with UTF-8 mode enabled and retain its result.
- Confirm `SKILL.md` contains every policy required by the complete acceptance matrix.
- Confirm the private instance JSON contains the current user's resource IDs and that `references/config.md` contains no tenant identifiers.
- Read the live Feishu schemas as `user` and confirm they match the configured field names, IDs, types, and select options.
- Treat local JSON snapshots as historical artifacts; they do not replace live schema read-back.

### Phase B: Isolated sandbox setup

- Create or designate non-canonical personal-test and enterprise-test destinations plus test indexes.
- Keep sandbox IDs in a separate ignored test-run manifest; never write them into `references/config.md` or another distributable file.
- Confirm the sandbox is accessible as `--as user`.

### Phase C: Safe write-path tests

- Execute T01-T17 and T19 with synthetic data.
- Use read-before-write and read-back verification for every mutation.
- Execute table writes serially.

### Phase D: Failure-path tests

- Prefer dry-run, controlled invalid sandbox identifiers, or observable non-mutating failures.
- Do not intentionally break canonical links, permissions, or documents.
- Do not create an externally visible partial canonical write merely to test recovery.

### Phase E: Regression and report

- Re-run duplicate and retrieval cases after all updates.
- Verify canonical personal and enterprise indexes contain no test artifacts.
- Produce a final pass/fail table, evidence links, unresolved defects, and test-resource manifest.

## Stop conditions

Stop the run and report before continuing when:

- a command targets a canonical production token unexpectedly;
- a prohibited value appears in a planned payload or output;
- a write result cannot be verified;
- identity is not `user`;
- resource ownership or destination is ambiguous;
- a delete, move, permission change, destructive overwrite, or bulk migration would be required;
- a test failure suggests continued execution could create duplicates or expose personal data.

## Execution gate

Run Phase A after every schema or policy change. Create or mutate a Feishu sandbox only after explicit authorization for that test run. Never execute acceptance cases against canonical personal or enterprise knowledge resources.
