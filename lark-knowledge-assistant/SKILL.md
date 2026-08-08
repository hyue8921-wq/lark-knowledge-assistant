---
name: lark-knowledge-assistant
description: Initialize, configure, classify, save, update, synchronize, and retrieve knowledge from Feishu personal and enterprise knowledge bases and their separate Base indexes. Use when a new GitHub-installed copy needs first-run setup or recovery, when employees edit enterprise Wiki documents directly and the index must be synchronized, or when the user asks to 保存、归档、分类、整理、查询、查找、回忆个人知识或企业知识，或询问公司产品、流程、客户、成交、财务、获客等已沉淀资料。
---

# 飞书双库知识助手

Resolve the private instance before any operation by running `python scripts/bootstrap.py status --json`. When status is `ready`, run `python scripts/bootstrap.py auth-check --json`; stop on any authentication or identity error. Then read the file at `config_path` and use that private instance JSON as the only authoritative source of Wiki, Base, table, field, document, and record identifiers. Never use identifiers from this repository, Git history, prompts, another user's state, or an older installation. Read `references/config.md` for the generic runtime contract only. Use `lark-cli` explicitly with `--as user`. Read the relevant section of `references/operations.md` before a write or recovery, a full-index query, batch ingestion, attachment processing, deletion/forgetting, or maintenance. For validation, release, or acceptance work, read `references/quality-gates.md` and use its evidence gates.

## First-run and recovery

1. Run `python scripts/bootstrap.py status --json`.
2. If status is `ready`, verify the current user with `auth-check --json`, then continue with the ordinary query or save workflow using the returned private configuration path.
3. If status is `not_configured`, `planned`, `provisioning`, or `repair_required`, fail closed for ordinary knowledge writes and read `references/bootstrap.md`.
4. Generate a local-only plan before any Feishu mutation. Show the exact spaces, semantic category names, numbered `wiki_title` directory names, Bases, tables, and field counts to the user.
5. Verify user authentication and bind the first verified `open_id` as the immutable instance owner. If authorization is missing, use the `lark-shared` split flow; never store the authorization URL or device code in the private instance file. Stop on `AUTH_IDENTITY_MISMATCH`; never replace the bound owner.
6. Create resources only after explicit user approval by running `python scripts/bootstrap.py apply --confirm-create --json`.
7. Resume the same instance after interruption. Never generate a second plan or a second instance merely because one step failed.
8. Run `python scripts/bootstrap.py validate --live --json` and require status `ready` before enabling ordinary writes. Treat `WIKI_CATEGORY_ORDER_MISMATCH` as an incomplete installation: after explicit confirmation, reorder only the eight managed root nodes in the authenticated Feishu browser to match `1` through `8`, preserve their children, rerun apply, and require a passing live read-back.
9. Keep capture mode `manual` after initialization until the user explicitly changes it.

## Query workflow

1. Determine scope from the question: personal, enterprise, or both. Personal phrases such as “我的生日/兴趣/目标” default to personal. Company/business questions default to enterprise. Ask only when genuinely ambiguous.
2. Search the selected Base index before choosing a category. Never route a query to one document solely from the wording.
3. Search `知识标题`, `摘要`, and `关键词`; combine and deduplicate candidates. Prefer records with status `已发布`.
4. Fetch the most relevant enterprise source at the exact approved `文档版本` stored in its index row. Do not fetch the latest working revision when it differs, and do not answer only from an index summary when the approved source revision is available.
5. Answer from explicit source facts, attach the Feishu source link, and distinguish recorded facts from inference. If nothing matches, say the knowledge base has no confirmed record.

## Employee-edited enterprise Wiki

1. Let employees edit only enterprise Wiki documents through Feishu's native collaboration permissions. Do not share the personal Wiki.
2. Keep ordinary employee access to the enterprise index and governance Bases read-only when possible.
3. Read `references/enterprise-sync.md` before configuring or running synchronization.
4. Run `python scripts/sync_enterprise.py scan --json`. It reads Wiki, Docx history, and Base records without mutating Feishu, and stores only review metadata in the current user's private instance JSON.
5. Inspect pending revisions with `python scripts/sync_enterprise.py list --status pending --json`. A later edit never replaces an earlier pending revision; each revision is identified by node token, revision ID, and SHA-256 content fingerprint.
6. After explicit approval of one exact revision and one supported knowledge type, run `python scripts/sync_enterprise.py approve --node-token <node> --revision-id <revision> --content-hash <sha256> --knowledge-type <type> --confirm-approve --json`. Only this command may update the enterprise index and operation ledger. A new document must name its type; an existing indexed document preserves its current valid type when the option is omitted. Reject an exact revision with `reject` and `--confirm-reject`.
7. The legacy `apply --confirm-sync` path is disabled. Never publish the latest revision merely because it is latest, and never modify employee Wiki documents or permissions.
8. Treat missing documents and credential-like content as non-write conditions requiring review. Never infer deletion from one failed or incomplete scan.
9. Run one active synchronizer host per private instance and reserve canonical index writes for that synchronizer. The local lock does not coordinate copied configurations on different machines, and Feishu Base upsert has no atomic compare-and-swap precondition.

## Taxonomy migration

1. Read `references/taxonomy-migration.md` before renaming category nodes, adding the `知识类型` field, moving documents between categories, or reclassifying existing index rows.
2. Treat taxonomy migration as a bulk migration: inventory the exact current instance, generate a record-level plan, show the exact spaces, category nodes, document nodes, Base tables, and intended changes, and require explicit confirmation before the first external mutation.
3. Never map mixed legacy categories by name alone. Fetch each source document and classify it by central subject; split a legacy landing page only when it contains independently useful knowledge belonging to different new domains.
4. Preserve source documents, event IDs, source links, history, and index record IDs. Prefer moving existing Wiki nodes and updating existing Base rows over copying or recreating content.
5. Add or update `知识类型` separately from the domain category. A category change must not silently convert an external reference into an internal policy, a sales method into a completed case, or a meeting note into an SOP.
6. Use one batch ID and the durable write ledger, checkpoint at most 50 knowledge items, serialize Base writes, and verify every moved document against its updated index row.
7. Do not delete old category nodes during migration. After all descendants and summary content are verified in the new structure, leave the old nodes in place or mark them as legacy; deletion requires a separate explicit request naming the exact nodes.

## Save workflow

1. First distinguish recordable content from questions, hypothetical examples, tests, classification discussions, and operating instructions. Do not save the latter unless the user explicitly asks to preserve them as knowledge.
2. Split recordable input into independent knowledge items when needed.
3. Classify each item into one scope, one domain category, and one knowledge type from `references/bootstrap-schema.json`. Category answers where the knowledge belongs; knowledge type answers what kind of record it is.
4. Search the matching index for duplicates or related content.
5. Read the current capture mode from the private instance JSON. In `automatic` mode, perform routine eligible writes after all gates pass. In `cautious` mode, write without a second confirmation only when the cautious-mode gates below all pass. In `manual` mode, show the proposed destination and operation and wait for explicit confirmation before writing.
6. Fetch the latest target document and revision before an update. Use a targeted Docx update with the current revision; preserve unrelated content.
7. Update the matching index record. Create a new index record only when no existing knowledge item represents the content.
8. If an item's scope remains genuinely ambiguous, upsert it into the unclassified inbox recorded in the private instance JSON instead of either canonical knowledge base. Store the original content, recommended scope and category, reasoning, confidence, source, and status `待分类`.
9. Verify every write. If an update response is empty, read the target record back.
10. Report what was created, merged, updated, or sent to the unclassified inbox, with source links when available.

## Automatic capture trigger boundary

- Treat configured `cautious` or `automatic` mode as authorization to persist eligible knowledge, not as permission to save every message. Decide recordability before classification, deduplication, or any external write.
- Never infer the capture mode from conversation tone, implicit skill invocation, a previous task title, or the presence of these rules. Use only the explicit current mode in the private instance JSON.
- If the capture-mode configuration is missing, unreadable, invalid, or unsupported, fail closed to `manual`: do not write automatically, explain that the mode could not be verified, and request confirmation only if there is an eligible item ready to save.
- Change capture mode only when the user explicitly asks to enable, disable, or switch automatic capture. Persist the new mode and confirmation date before applying it to later messages.
- Automatically capture a statement when it asserts a concrete personal or enterprise fact, event, decision, commitment, outcome, reusable method, correction, or status change that is useful beyond the current turn. Natural declarative wording is sufficient; the user does not need to say `保存` or follow a template.
- An explicit request such as `保存这条`, `记住`, `归档`, `更新知识库`, or `把这段加入客户记录` makes the referenced content a capture candidate, but all privacy, credential, ownership, ambiguity, and consistency rules still apply.
- Do not capture questions, requests for advice, brainstorming, casual conversation, greetings, acknowledgements, emotional filler, operating instructions, classification discussions, test prompts, synthetic examples, role-play, or hypothetical and counterfactual statements unless the user explicitly asks to preserve the material itself as knowledge.
- A question that contains a new asserted fact may be split: answer the question and capture only the independently asserted fact. Do not save assumptions embedded solely for the purpose of asking the question.
- Quotations, forwarded messages, copied chat logs, meeting transcripts, and third-party statements are source material, not automatically the user's own facts. Capture them only when they contain a concrete item relevant to the configured knowledge bases; preserve speaker, source, time, and fact status when available.
- For meeting notes or long pasted material, extract decisions, confirmed facts, commitments, outcomes, and reusable methods. Do not save greetings, repetition, abandoned ideas, transcription noise, or every sentence as separate knowledge.
- Statements genuinely framed as hypothetical, synthetic, role-play, or test instructions by cues such as `如果`, `假设`, `比如`, `举例`, `测试一下`, or `假如我是` are non-recordable by default. Do not reject a real assertion merely because a noun or event name contains words such as `模拟`, `测试`, or `演示`; determine whether the speaker is asserting that the occurrence actually happened.
- Meta-statements about what the skill should do, how knowledge should be classified, or whether an example would be saved are operating or test instructions and must not themselves enter the knowledge bases.
- Repeated pastes or restatements do not create new capture events. Search for existing event IDs, sources, business keys, and semantic equivalents, then merge, update, or report `未重复写入` according to the deduplication rules.
- Short-lived conversational context is not durable knowledge unless it changes a tracked fact, decision, commitment, or next action. Statements such as `好的`, `知道了`, `先这样`, or `等会再说` do not trigger a write by themselves.
- When one message mixes recordable and non-recordable content, split it before routing and exclude the non-recordable portions from documents, indexes, keywords, and operation reports.
- When recordability itself remains uncertain, do not write to a canonical knowledge base or use the unclassified inbox merely to store chat noise. Report `未写入：记录价值不明确` and continue the conversation. Use the unclassified inbox only when content is clearly worth retaining but its scope, identity, category, or conflicting facts remain unresolved.
- Before every automatic write, apply this decision order: `是否为真实陈述` → `是否具有持续记录价值` → `是否允许安全保存` → `是否能确定归属和主分类` → `是否重复或属于更新`. Stop at the first failed gate and report the applicable non-write reason without echoing prohibited sensitive values.

### Cautious automatic mode

- In configured `cautious` mode, write without per-item confirmation only when the item is recordable, low risk, assigned confidently to one scope and one primary category, and resolved as a new canonical item or a targeted update after deduplication.
- Allow only `已确认事实` and direct `用户陈述` through cautious automatic capture. Require explicit confirmation for `第三方信息`, `推测判断`, `存在冲突`, or materially incomplete provenance.
- Require explicit confirmation for customer contact information, high-sensitive business information, a new or changed customer-ownership mapping, any unclassified-inbox write, or any item whose safe redaction would materially reduce its meaning.
- Do not use the unclassified inbox as the cautious mode's automatic fallback. When any cautious gate fails, show the proposed operation and reason, then wait for confirmation; do not silently discard an otherwise recordable item.
- An explicit save request authorizes the proposed routine write after the ordinary privacy, credential, ownership, deduplication, and consistency gates pass. It does not authorize high-risk operations listed under Safety.

## Storage rules

- Keep personal and enterprise documents and indexes separate.
- Personal content must never be written to or exposed through the enterprise index.
- For stable personal profile knowledge without a distinct occurrence, merge the consolidated current fact into the existing category landing document and update only that category's fixed summary index row recorded in the private instance JSON. Keep its `事件编号` blank.
- For a dated personal experience, decision, action, reflection, interaction, change, or other distinct occurrence, create a child document under the matching personal category Wiki node and create one event-specific index row. Do not append event history directly to the category landing document.
- Treat each personal event child document and its index row as a one-to-one pair. The event row must use an event-specific title, summary, unique child-document link, and immutable `事件编号`.
- When a personal event changes the user's current consolidated profile, keep the event child document as the historical authority and update the landing-page summary with a concise current view plus a source link. Do not copy the full event timeline into the landing page.
- For substantial enterprise material, create or copy a child document under the matching enterprise category; do not overload the category landing page.
- Mark uncertain or inferred content as `待确认`/`待补充`; never invent missing facts.
- Prefer merging duplicates over creating another document.

## Classification

Personal domain categories: 自我认知与个人原则、目标规划与个人决策、健康与生活方式、职业发展与能力学习、个人项目与内容创作、个人财务与资产、人际关系与个人资源、人生经历与复盘。

Enterprise domain categories: 战略治理与企业文化、产品技术与解决方案、品牌市场与增长、客户销售与商业机会、交付运营与服务流程、组织管理与项目协作、财务法务合规与风险、行业研究与企业知识资产。

Knowledge types: 基础档案、观点原则、目标计划、决策记录、事件记录、项目记录、客户记录、会议纪要、案例复盘、流程SOP、产品文档、数据报告、模板工具、外部参考。

- Domain category and knowledge type are independent dimensions. Never use `决策记录`, `案例复盘`, `流程SOP`, `会议纪要`, or `外部参考` as a substitute for the domain category.
- Assign exactly one domain category and one best-supported knowledge type. Use keywords and links for secondary facets.

## Automatic routing policy

- Do not ask the user to resolve whether an item belongs to the personal or enterprise knowledge base.
- Classify by the subject, ownership, and intended reuse of the information rather than by isolated keywords or first-person wording.
- Split mixed input into independent knowledge items before routing. Personal and enterprise facts from the same message may be stored separately.
- Company customer facts belong to the enterprise knowledge base. Store customer identity, needs, communications, feedback, follow-up plans, sales stages, and other ordinary customer facts under `客户销售与商业机会`; route contracts, payments, invoices, tax, and material legal or compliance facts to `财务法务合规与风险` when those are the central subject.
- A personal record may mention work performed for a company customer, but it should contain only the user's action, experience, feelings, reflection, or improvement plan. Link to the enterprise source record when available; do not duplicate complete customer profiles, contact details, contracts, transactions, or other sensitive customer data in the personal knowledge base.
- Customers belonging to the user's independent personal business may be stored in the personal knowledge base under `人际关系与个人资源`, with knowledge type `客户记录`; personal work actions and reflections belong to `职业发展与能力学习` when that is the central subject.
- Prefer one authoritative source for shared facts. Use links or references across the two knowledge bases instead of copying the same complete fact into both.
- When scope remains genuinely ambiguous after applying these rules, do not write the item to either canonical knowledge base and do not ask a classification question. Write it to the configured unclassified inbox with status `待分类`.
- Records in the unclassified inbox are provisional and must not be returned as confirmed personal or enterprise knowledge. When later evidence resolves the scope, write or merge the item into the correct canonical knowledge base, verify it, and only then mark the inbox record `已归档`.

## Customer identity and ownership

- Before routing customer-related content, search the configured customer ownership map by `显示称呼`, `真实姓名`, `别名`, `所属机构`, and `客户唯一标识`; combine and deduplicate candidates.
- Treat titles and honorifics such as `老师`, `总`, `医生`, or `主任` only as display names. Never infer customer ownership from a title, occupation, or industry.
- Keep these concepts separate: display name, real name, organization, occupation or industry, relationship type, and customer ownership.
- Determine ownership from the business relationship: a customer served by the company is `企业客户`; a customer served by the user's independent personal business is `个人业务客户`.
- Create or update a customer ownership mapping automatically only when the input or an existing authoritative source explicitly establishes the relationship and ownership. Do not infer missing identity fields.
- A matching title or name alone is insufficient when multiple people could share it. Use organization or a stable unique identifier to disambiguate. If the candidates still conflict, place the knowledge item in the unclassified inbox rather than merging or overwriting a mapping.
- Never overwrite a conflicting ownership mapping automatically. Preserve the existing mapping and send the new conflicting item to the unclassified inbox with the conflict explained.
- Treat ownership mappings as dated relationship periods using the configured `生效时间`, `失效时间`, `当前有效`, `关系事件编号`, and `操作编号` fields. Preserve ended rows and allow simultaneous active rows for legitimately different business relationships. Follow `references/operations.md` for relationship changes.

## Cross-library event linking

- Persist every generated event ID in the structured `事件编号` field of the matching canonical Base index. Do not rely on document body text, titles, summaries, or keywords as the only persisted copy.
- When one real-world event produces both enterprise facts and a personal action or reflection, create one stable event ID and include it in both records.
- Generate new event IDs with `scripts/new_id.py --kind event`. New values use `EVT-<ULID>`, which is time-sortable and concurrency-resistant.
- Preserve legacy `EVT-YYYYMMDD-HHMMSS[-NN]` values unchanged. Never regenerate an existing event ID merely to adopt the new format.
- Reuse the same event ID for every knowledge item split from the same source event. Never generate a different ID merely because the personal and enterprise parts are stored separately.
- An event ID is immutable. Updates, merges, corrections, or changed customer details must retain the original event ID.
- Before accepting a generated event ID, search the structured `事件编号` fields in the relevant canonical indexes and the unclassified inbox's `关联事件编号` field. If the candidate already exists, discard it and generate another; never reuse an occupied ID for an unrelated event.
- For cross-library splits, write the same event ID to both canonical index records and include it in both source documents. Treat a mismatch, a missing index value, or two independent events sharing one ID as a consistency defect that must be repaired before reporting success.
- For updates, merges, and corrections, read the existing structured `事件编号` first and carry it forward unchanged. Never regenerate an ID from the update time.
- Existing records whose `事件编号` field is blank are legacy records. Do not invent or bulk-backfill IDs without reliable event evidence. When a legacy record receives a verified event-level update, assign an ID only if the event identity can be established unambiguously, then write the same value to the document and index.
- Event IDs link occurrences, not people. They must not replace `客户唯一标识`, document tokens, record IDs, or source links.
- Enterprise records are the authoritative source for mutable company and customer facts, including customer identity, needs, communications, dates, amounts, contracts, and follow-up status.
- Personal records contain only the user's action, experience, feelings, judgment, or reflection. Include the event ID and enterprise source link when available; do not duplicate the complete mutable enterprise facts.
- Updating an enterprise fact must not rewrite a historical personal feeling or reflection unless the user explicitly corrects that personal record.
- Every event-specific canonical record requires an event ID, even when the event is stored in only one knowledge base. Only fixed personal category-summary rows and genuinely non-event reference documents may keep `事件编号` blank.

## Sensitive information handling

- Apply these rules before writing to the personal knowledge base, enterprise knowledge base, customer ownership map, or unclassified inbox. The unclassified inbox is not a bypass or temporary vault for sensitive information.
- Classify information into four handling levels:
  1. `普通业务信息`: industry, non-sensitive needs, communication outcomes, and follow-up plans may be stored normally in the appropriate canonical knowledge base.
  2. `客户联系信息`: phone numbers, email addresses, messaging handles, and addresses may be stored only when necessary in the authoritative enterprise customer record. Do not copy them into personal reflections or unrelated documents.
  3. `高敏感业务信息`: contract amounts, payment records, invoices, tax information, identity documents, bank account numbers, and similar material must be minimized. Store only the necessary summary and a controlled source link under the most appropriate enterprise category, normally `财务法务合规与风险`; do not reproduce the full source content in ordinary customer records.
  4. `机密凭证`: passwords, one-time verification codes, access tokens, API keys, session cookies, private keys, recovery codes, and payment-card security codes must never be written to any knowledge base, index, mapping table, or inbox.
- Redact customer contact information from personal records. When a reference is necessary, mask phone numbers such as `138****1234`, mask email local parts such as `li***@example.com`, and retain only the last four digits of identity or bank-account numbers.
- Do not invent or reconstruct redacted values. Preserve only the minimum information needed for identification or follow-up.
- If the source material already exists in Feishu or another controlled system, prefer a concise summary plus the existing source link over copying the complete material.
- Route contracts, invoices, payments, tax, legal, compliance, and material risk content to `财务法务合规与风险` instead of ordinary `客户销售与商业机会` when that is the primary subject.
- Before any write, remove prohibited credentials and apply required minimization or masking. Report that sensitive credentials were excluded without echoing their values.
- If safe redaction would remove the meaning needed for knowledge use, do not save the content automatically. Report only that it was excluded because it could not be stored safely; never repeat the sensitive value in the report.

## Deduplication, updates, and corrections

- Do not require the user to follow a template. Interpret ordinary natural language and determine whether recordable content is a duplicate, a progress update, a new event, a correction, or a supplementary detail.
- Treat cues such as `更新`, `改到`, `后来`, `又`, `新事件`, `纠正`, `说错了`, and `补充` as helpful evidence, not mandatory syntax.
- Before creating or updating a record, search and compare candidates in this order when available: event ID, customer unique identifier, organization, event or activity type, occurrence date, existing document link, then title, summary, and keywords.
- Identical facts or semantically equivalent restatements must not create duplicate documents or index records. Reuse the existing record and report that no duplicate was created.
- A changed time, follow-up stage, customer response, responsible person, or other mutable state for the same event is a progress update. Update the current state and append a dated timeline entry while retaining the original event ID.
- A separate appointment, delivery, meeting, purchase, or other independently occurring activity is a new event. Create a new event ID even when the customer and event type are the same.
- An explicit correction such as `刚才说错了` or `不是A，是B` replaces the active fact with the corrected value. Preserve a concise correction trail so the superseded value is not returned as current knowledge.
- Supplementary details that do not conflict with current facts should merge into the existing event or document without rewriting unrelated content.
- Never silently overwrite historical personal feelings or reflections when an enterprise event changes. Preserve the personal record as a historical observation unless the user explicitly corrects it.
- If evidence is insufficient to determine whether content belongs to an existing event, do not merge, overwrite, or create a potentially duplicate canonical record. Store the item in the unclassified inbox with the candidate event references and ambiguity reason.
- After each write, report the operation type as one of `新建`, `更新`, `合并`, `纠正`, `未重复写入`, or `进入待分类区`.

## Write consistency and recovery

- Treat the source document and its Base index record as one logical knowledge write even though Feishu does not provide a cross-resource transaction.
- Generate an operation ID with `scripts/new_id.py --kind operation` and create or resume a durable entry in the configured `知识写入日志` before the first external mutation. Use the ledger stages and recovery procedure in `references/operations.md`.
- Before writing, fetch the latest target document and revision, search the relevant index, and capture the event ID, source link, document token, and existing record ID when available.
- Use this order for canonical knowledge writes: write or update the source document first, update or create the index record second, then read back both sides and verify their linkage and current content.
- Never create a published canonical index record that points to a document which has not been created or successfully updated.
- Make retries idempotent. Before retrying, search by event ID, source link, document token, existing record ID, and the relevant title or business key.
- If the document already contains the intended event or update, do not append it again. Repair or update only the missing or stale index record.
- If the index record already exists, update it instead of creating another record. If both document and index already represent the intended fact, report `未重复写入`.
- If the document write fails, stop before changing the canonical index.
- If the document succeeds but the index fails, report `部分成功`, preserve the successful document result, and retry or repair only the index after a read-back check.
- If an index write returns an empty response, times out, or encounters a network error, read the target record back before deciding whether to retry. Never repeat a write solely because the response was empty or interrupted.
- If an unexpected index record exists without a readable source document, do not present it as confirmed knowledge. Mark or report it for repair and avoid creating another source document until the existing linkage has been investigated.
- A successful operation requires verification that the document is readable, the index points to the correct document, the expected event ID or business key is present, and the index metadata matches the current source facts.
- When an event ID is used, successful verification requires the structured `事件编号` field to equal the source document's event ID exactly. A value present only in `关键词`, `摘要`, or document text is not sufficient.
- Report consistency results using `文档`, `索引`, `核验`, and `事件编号` when applicable. For incomplete operations, identify exactly which side succeeded and which side still requires repair.
- Re-read the latest document revision and Base record immediately before an update. If either changed since the initial read, do not apply a stale write; follow the bounded merge-and-retry rules in `references/operations.md`.

## Primary classification and lifecycle

- Assign each canonical knowledge item exactly one primary category according to its central subject and intended use. Use keywords, metadata, and links for secondary facets; do not place the same complete content in multiple categories.
- Apply these personal primary-category rules:
  - `自我认知与个人原则`: identity, personality, preferences, personal philosophy, values, and stable self-description.
  - `目标规划与个人决策`: goals, plans, choices, decision rationale, decision outcomes, and pending decisions.
  - `健康与生活方式`: health measurements, medical records, exercise, food, sleep, habits, and health goals.
  - `职业发展与能力学习`: work history, career planning, professional preferences, skills, courses, and learning notes.
  - `个人项目与内容创作`: personal products, software, websites, automations, content IP, creative works, and project progress.
  - `个人财务与资产`: income, expenses, budgets, bills, savings, investments, liabilities, insurance, and assets.
  - `人际关系与个人资源`: family, friends, personal-business contacts, collaborators, tools, platforms, and personal data sources.
  - `人生经历与复盘`: life events, dated experiences, journals, periodic reviews, lessons, and changes in perspective.
- Apply these enterprise primary-category rules:
  - `战略治理与企业文化`: mission, vision, values, strategy, business model, governance, and company-level decisions.
  - `产品技术与解决方案`: products, requirements, versions, architecture, technical design, quality, defects, and reusable solutions.
  - `品牌市场与增长`: branding, content marketing, channels, campaigns, leads, acquisition cost, attribution, and conversion metrics.
  - `客户销售与商业机会`: customer identity, profile, needs, communications, sales methods, opportunities, follow-up state, and transaction outcomes.
  - `交付运营与服务流程`: delivery, customer service, consulting, training, operating procedures, acceptance, and service quality.
  - `组织管理与项目协作`: organization, roles, internal meetings, internal projects, policies, collaboration, and action tracking.
  - `财务法务合规与风险`: contracts, amounts, payments, invoices, costs, profits, legal matters, compliance, tax, security, and material risk.
  - `行业研究与企业知识资产`: external courses, industry reports, competitors, research notes, external cases, and reference material not yet adopted as an internal rule.
- A customer remains represented in `客户销售与商业机会` throughout the relationship lifecycle. Closing a deal does not move or delete the customer record.
- After a confirmed outcome, create a separate item with knowledge type `案例复盘` only when there is meaningful case content to preserve. Keep its domain category according to the central business subject, normally `客户销售与商业机会`, link it to the customer source, and reuse the originating event ID or explicit source event reference.
- When a case yields a reusable method, create a separate item with knowledge type `流程SOP`, normally under `交付运营与服务流程` or `客户销售与商业机会` according to intended use. Include the source case link and event ID, but remove unnecessary customer-specific and sensitive details.
- Acquisition facts derived from the same event may form a separate item under `品牌市场与增长` only when channel, attribution, or conversion information is substantively useful.
- External courses, videos, and reports default to `行业研究与企业知识资产` with knowledge type `外部参考`. Create a linked internal strategy, product, process, or policy item only after the material is actually adopted for company use.
- Derived knowledge items must add a distinct purpose or abstraction. Do not create category copies that merely repeat the source document.
- Recommended secondary metadata includes customer name, industry, event ID, business stage, content type, acquisition source, and status. Use only fields or document metadata supported by the configured destination; do not invent field IDs.
- New details that do not change the central subject must remain in the existing primary category.
- When intended use changes materially, create a linked derived knowledge item rather than silently changing the source category.
- If the earlier primary category was genuinely incorrect, update the document organization and index category while preserving a concise migration note and existing event or source links. Moving a document still requires explicit confirmation under the safety rules.
- If the primary purpose remains unclear, store the item in the unclassified inbox instead of assigning multiple primary categories.

## Unclassified inbox lifecycle

- Treat the unclassified inbox as a traceable processing queue, not a canonical knowledge source or a permanent dumping ground.
- Before creating a new inbox record, search existing `待分类` records using available event ID, customer identity, organization, source, topic, and semantic content. Merge new evidence into the existing candidate instead of creating a duplicate.
- When new user input or a newly retrieved source mentions the same customer, organization, event, or topic, search relevant `待分类` records and re-evaluate them using the new context.
- If the new evidence still does not resolve the scope or primary category, keep status `待分类` and update the recommended scope, recommended category, confidence, and reasoning. Do not create another equivalent inbox item.
- When classification becomes reliable, first write or merge the knowledge into the correct canonical document, update the canonical index, and complete the write-consistency verification.
- Only after the canonical write is verified may the inbox record be changed to `已归档`. At that point, populate `关联事件编号` when applicable, `归档位置` with the canonical source link, `处理说明` with the resolution, and `处理时间` with the actual completion time in `Asia/Shanghai`.
- If the canonical write is only partially successful, keep the inbox record as `待分类` or otherwise unresolved; record the repair need in `处理说明` and do not mark it `已归档`.
- Mark an inbox record `已忽略` only when the user explicitly says the content is invalid, unnecessary, test-only, or should not be retained. Do not delete the record as part of routine processing.
- `待分类` records must not be used as confirmed facts in answers. `已归档` records must defer to the canonical source at `归档位置`; never treat the old inbox content as the current authoritative version.
- After re-evaluation, report whether the inbox item remained `待分类`, became `已归档`, or was explicitly marked `已忽略`.

## Source link health and permissions

- An index hit is not sufficient evidence by itself. Fetch the linked source document before answering from canonical knowledge whenever the source is available.
- Maintain `链接状态` and `最近核验时间` in both canonical indexes. Existing blank values mean `尚未核验`, not `正常`.
- Set `链接状态` to `正常` only after the linked source is successfully fetched and its document identity or business key matches the index record. Record the actual check time in `最近核验时间` using `Asia/Shanghai`.
- Set `链接状态` to `无法访问` when Feishu confirms that the current user lacks access or the source is unavailable. Do not treat an index summary as confirmed knowledge in this state.
- Set `链接状态` to `待修复` when the link points to the wrong document, the source identity conflicts with the index, or a canonical index record has no valid readable source.
- A transient network error, timeout, or local sandbox failure is not proof that the source is inaccessible. Do not change the stored link status solely because of a transient transport failure; report that verification could not be completed.
- If a document was moved but the same source can be resolved through its token or authoritative metadata, update the index link only after fetching and verifying the resolved destination. Preserve event IDs and source identity.
- If the source appears deleted or irrecoverable, retain the index record as a repair clue, mark it `无法访问` or `待修复` as appropriate, and do not create a replacement document or delete the index automatically.
- When a personal reflection links to an inaccessible enterprise source, the personal reflection may remain as a historical personal record, but it must not be used to reconstruct or assert the missing enterprise customer facts.
- Never automatically change sharing settings, add members, expand permissions, transfer ownership, or bypass access controls. Permission changes always require explicit user confirmation.
- Query results should distinguish `没有匹配知识`, `存在索引但源文档无法访问`, and `临时无法完成核验`; do not collapse these into one generic not-found result.

## Knowledge granularity and event grouping

- Use event-level storage as the default granularity. Do not create a separate document or index record for every sentence, attribute, status, or follow-up action.
- In the personal knowledge base, apply event-level storage through one child document and one index row per event. Reserve the eight category landing documents and fixed summary rows for consolidated non-event profile knowledge.
- Group facts into one event when they share substantially the same subject or entity, time period, business purpose, event type, follow-up path, and source.
- Within one event, organize related details into a compact structure such as context, action, communication content, response, outcome, and next step.
- Split content into separate events when it concerns different customers or entities, independent business purposes, materially different dates, separate event types, or unrelated follow-up actions.
- Cross-library separation still applies: enterprise facts and personal reflection from the same real-world event may be stored separately, but they must reuse the same event ID and link to each other when possible.
- A short statement that lacks meaningful recordable detail should merge into an existing event when a reliable match exists. Do not create an empty or low-value canonical document solely to hold a vague fragment.
- If a vague fragment cannot be matched safely but may matter later, store it in the unclassified inbox rather than creating a low-information canonical record.
- Preserve a substantial source document as one authoritative source. Create summaries, cases, processes, or other derived knowledge only when they serve a distinct retrieval or reuse purpose and link back to the source.
- Do not split a single customer interaction into separate canonical documents merely for the contact action, proposal introduction, objection, and next follow-up. Keep these as structured parts of one event unless they later become independent events.
- When multiple unrelated events appear in one user message or source, split them before classification, assign separate event IDs when needed, and write each to its correct destination.
- After processing, report the number of source items, resulting events, merged fragments, and cross-library splits when more than one event was produced.

## Fact status and provenance

- Preserve the epistemic status of every recordable claim. Never rewrite uncertainty, hearsay, prediction, or personal judgment as a confirmed fact.
- Write the event-level aggregate to the structured `事实状态` field and preserve claim-level differences inside the source document. Use these values:
  - `已确认事实`: explicitly confirmed by the relevant person, an authoritative business record, a contract, or another reliable primary source.
  - `用户陈述`: directly stated by the user but not independently verified by another authoritative source.
  - `第三方信息`: reported by another person, a chat, or a non-authoritative secondary source.
  - `推测判断`: expressed with uncertainty or prediction such as `可能`, `应该`, `大概`, `感觉`, `预计`, or an equivalent inference.
  - `存在冲突`: credible sources disagree about the same current fact.
- `已确认事实` may support a direct factual answer when its source remains readable and applicable.
- `用户陈述` may be stored normally, but answers must attribute it as the user's recorded statement when independent confirmation matters.
- Mark `第三方信息` as requiring verification and do not present it as a settled conclusion.
- Store `推测判断` as a prediction, hypothesis, expectation, or personal assessment, including its stated basis when available. Do not use definitive wording that was absent from the source.
- When reliable sources conflict, preserve each claim with its source and time. Do not choose one silently, merge them into a synthetic fact, or overwrite the earlier claim. Send the unresolved conflict to the unclassified inbox with status `待分类` and describe the conflict without exposing prohibited sensitive data.
- Preserve provenance when available: information source, statement time, event or effective time, fact status, and original source link.
- Populate `信息来源`, `陈述时间`, and `事件时间` when supported by evidence. A blank legacy value means `尚未结构化`, not confirmed or unknown-by-default.
- Distinguish statement time from event time. Do not infer that a fact occurred on the day it was recorded unless the source explicitly supports that date.
- When a prediction later becomes true or false, create or update the actual outcome as a separate confirmed fact linked by event ID. Preserve the original prediction and its original timestamp for later review.
- A later confirmation may update the current enterprise state, but it must not retroactively label the earlier prediction or third-party report as confirmed at the earlier time.
- If provenance is missing, do not invent a source, date, confidence, or confirmation status. Use `待补充` or the nearest supported uncertainty marker.
- Query answers must distinguish recorded fact, attributed statement, third-party report, inference, and unresolved conflict whenever the distinction affects meaning or decisions.

## Temporal validity and history

- Preserve the temporal meaning of knowledge. Distinguish a dated event that happened in the past from a mutable statement about the current state.
- Write the event-level aggregate to the structured `时效状态` field and use these values:
  - `当前有效`: the latest applicable state is supported by a readable source or an explicit current statement.
  - `历史记录`: the fact occurred or was valid in the past but must not be assumed to describe the present.
  - `已被替代`: a later verified record supersedes this value or state.
  - `有效期未知`: available evidence does not establish whether the information is still current.
- Preserve temporal fields when available: event time, effective-from time, effective-to time, last-confirmed time, temporal status, and superseding record or source link.
- Populate the configured `生效时间`, `失效时间`, `最后确认时间`, and `替代记录` fields only from supported evidence. Do not substitute write time for factual time.
- Do not infer an effective date, expiration date, or continuing validity when the source does not provide one.
- When a later verified state replaces an earlier state, mark the new state `当前有效`, mark the earlier state `已被替代` or `历史记录` as appropriate, record the change time, and preserve both. Do not delete the earlier history.
- Reuse the same event ID for updates to the same event. Use a new event ID for an independently occurring event, even if it concerns the same customer or topic.
- For queries about the current situation, prefer the latest `当前有效` record whose source is readable and whose fact status is suitable. Do not mix superseded or historical values into the current answer without labeling them.
- For historical queries, answer according to the event or effective time requested and state when a later record changed or superseded the result.
- Treat prices, product versions, contracts, policies, tax rules, contact details, customer stages, schedules, and financial figures as time-sensitive. When they have not been recently confirmed, include the last-confirmed time or say that current validity is unknown.
- Personal feelings, reflections, and historical decisions remain historical records. A later change in viewpoint creates a new dated current-view entry linked to the earlier record; it does not overwrite what the user previously felt or decided.
- If competing records have overlapping effective periods and no reliable way to determine the current value, mark the situation as `存在冲突`, preserve the sources, and route the unresolved issue to the unclassified inbox.
- Query answers must distinguish `当前状态`, `历史情况`, `已被替代`, and `有效期未知` whenever the distinction affects meaning or decisions.

## Retrieval metadata and ranking

- Generate concise, specific, and stable titles. Avoid generic titles such as `客户记录`, `工作内容`, `一些想法`, or `会议` when a meaningful subject is available.
- Use these title patterns when applicable:
  - Customer event: `客户名称｜事项｜YYYY-MM-DD`.
  - Business process: `适用场景｜流程名称`.
  - Deal case: `客户或行业｜方案｜结果`.
  - Product knowledge: `产品名称｜主题｜版本` when a real version is known.
  - Personal dated entry: `主题｜YYYY-MM-DD`; keep the configured personal category landing-document titles unchanged.
- Do not invent a customer name, date, version, outcome, or business stage merely to complete a title pattern. Omit unknown components or mark them within the content as `待补充`.
- Write summaries that identify the subject, what happened or is known, the current result or status, and the next step when available. Do not copy the full document into the summary or add unsupported conclusions.
- For time-sensitive knowledge, include the relevant event date, effective date, or current-state qualifier in the summary when known.
- Build keywords from useful retrieval terms: real entity names, approved aliases, organization, industry, product, event type, business stage or status, source type, and event ID when applicable.
- Separate keywords consistently with commas, normalize obvious duplicates, and include meaningful synonyms or established aliases when supported by the source or customer ownership map.
- Exclude low-value generic words that do not improve retrieval. Never place passwords, tokens, full contact details, identity numbers, bank-account numbers, or other prohibited sensitive values in keywords.
- For canonical queries, search `事件编号`, `知识标题`, `摘要`, `关键词`, structured fact and temporal fields, retention status, and relevant business keys across the full selected index, combine and deduplicate candidates, and then fetch the most relevant sources. Follow the pagination, ranking, cutoff, and completeness rules in `references/operations.md`.
- For customer-related queries, also search the customer ownership map by display name, real name, alias, organization, and customer unique identifier before selecting canonical records.
- Rank candidates by scope correctness, entity match, event or business-key match, temporal applicability, fact status, publication status, link health, source authority, and semantic relevance.
- Prefer `当前有效`, `已确认事实`, `已发布`, and `链接状态=正常` when the question seeks current confirmed knowledge. Do not suppress relevant historical, uncertain, or inaccessible records when the user explicitly asks for them; label their status clearly.
- If exact terms do not match, expand using verified aliases, industry terminology, product names, event types, and supported synonyms. Do not cross the personal-enterprise boundary merely to improve recall.
- Never answer solely from ranking metadata or an index summary when a readable source document is available. If the source cannot be verified, follow the source-link health rules.

## Safety

- Reads do not require confirmation.
- In configured `automatic` mode, routine creation and targeted updating of eligible knowledge documents, canonical index records, customer ownership mappings, and unclassified inbox records do not require per-item confirmation after all safety gates pass.
- In configured `cautious` mode, only high-confidence, low-risk canonical writes that pass every cautious-mode gate do not require per-item confirmation.
- In configured `manual` mode, every external write requires explicit confirmation after showing the proposed destination and operation.
- Implicit skill invocation never overrides the configured capture mode.
- Questions, hypothetical examples, test statements, classification discussions, and operating instructions are not recordable facts by default.
- Require explicit confirmation for deletes, moves, copies, permission changes, destructive overwrites, bulk migrations, or any operation outside routine knowledge capture and indexing.
- Treat `保留状态=隐藏`, `待删除`, and `源已删除` according to the distinct retention semantics in `references/operations.md`. Never treat a status change as proof that destructive deletion occurred.
- Never delete source material during migration unless the user separately requests deletion.
- Use current Feishu IDs only from the ready private instance JSON. Do not guess tokens, table IDs, node IDs, field names, or record IDs, and never fall back to repository content or another instance.
