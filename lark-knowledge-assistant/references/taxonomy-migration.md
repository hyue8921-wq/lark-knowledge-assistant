# Taxonomy migration: legacy 14-node model to domain-and-type model

## Target model

- Personal domains: `自我认知与个人原则`, `目标规划与个人决策`, `健康与生活方式`, `职业发展与能力学习`, `个人项目与内容创作`, `个人财务与资产`, `人际关系与个人资源`, `人生经历与复盘`.
- Enterprise domains: `战略治理与企业文化`, `产品技术与解决方案`, `品牌市场与增长`, `客户销售与商业机会`, `交付运营与服务流程`, `组织管理与项目协作`, `财务法务合规与风险`, `行业研究与企业知识资产`.
- Knowledge types: `基础档案`, `观点原则`, `目标计划`, `决策记录`, `事件记录`, `项目记录`, `客户记录`, `会议纪要`, `案例复盘`, `流程SOP`, `产品文档`, `数据报告`, `模板工具`, `外部参考`.

The domain category answers where knowledge belongs. `知识类型` answers what kind of record it is. Every canonical item has one primary domain and one best-supported type.

## Legacy personal routing

| Legacy category | Default target | Semantic exceptions |
|---|---|---|
| 个人哲学 | 自我认知与个人原则 | None unless the item is a dated reflection, which belongs to 人生经历与复盘 |
| 三观 | 自我认知与个人原则 | Preserve inferred or unconfirmed values as such |
| 历史决策 | 目标规划与个人决策 | Use type 决策记录; conflicts remain unresolved rather than being guessed |
| 性格和身体状况 | 健康与生活方式 | Identity, personality, and stable preferences move to 自我认知与个人原则 |
| 工作和经济状况 | No blind default | Career and work preferences → 职业发展与能力学习; personal products and creative projects → 个人项目与内容创作; actual money, budgets, bills, assets, or liabilities → 个人财务与资产 |
| 资源人脉 | 人际关系与个人资源 | Project-specific tools may stay with the project when they have no independent reuse value |
| 阅历和梦想 | No blind default | Goals → 目标规划与个人决策; project concepts → 个人项目与内容创作; actual experiences and reviews → 人生经历与复盘 |

## Legacy enterprise routing

| Legacy category | Default target | Semantic exceptions and type |
|---|---|---|
| 使命愿景价值观 | 战略治理与企业文化 | External courses and articles → 行业研究与企业知识资产 / 外部参考 until formally adopted |
| 成交案例 | 客户销售与商业机会 | Sales frameworks and scripts → 流程SOP or 模板工具; use 案例复盘 only for a real completed outcome with reusable lessons |
| 业务流程 | 交付运营与服务流程 | Internal meetings/projects → 组织管理与项目协作; product specifications/tests → 产品技术与解决方案; external tutorials → 行业研究与企业知识资产 |
| 产品数据 | 产品技术与解决方案 | Customer-specific commercial facts remain under 客户销售与商业机会 |
| 客户数据 | 客户销售与商业机会 | Contracts, invoices, payments, tax, legal and material compliance facts → 财务法务合规与风险 |
| 财务法务税务 | 财务法务合规与风险 | General external management or governance courses → 行业研究与企业知识资产 |
| 获客数据 | 品牌市场与增长 | Reusable sales-conversion scripts may belong to 客户销售与商业机会 |

## Required migration plan

1. Resolve and authenticate the ready private instance; never use repository links as resource identifiers.
2. Inventory both Wiki spaces recursively and read all canonical index rows with complete pagination.
3. Fetch every candidate source document needed to resolve a mixed legacy category.
4. Produce a record-level plan containing source node, current category, target category, knowledge type, reason, index record ID, event ID, and sensitivity flag.
5. Create the sixteen target category landing nodes and eight personal fixed summary rows only when absent. Do not create duplicates on resume.
6. Add `知识类型` and update category select options through read-modify-write while preserving existing field settings.
7. Start one batch ledger operation. For each item, move the existing Wiki node, update the existing index row, and read back both sides before checkpointing success.
8. For mixed personal landing pages, create or update the appropriate new landing summaries from supported source statements and keep provenance links. Do not fabricate missing profile knowledge.
9. Keep legacy category nodes and migration notes until the user separately approves deletion.
10. Validate that every published index row points to a readable source under the expected new category and that every structured event ID remains unchanged.

## Project-specific legacy examples

- `成交话术框架：12模块客户引导路径`, `销售逻辑：五阶段十五方法`, and `销售沟通七项原则` → `客户销售与商业机会`, normally type `流程SOP` or `模板工具`, not `案例复盘`.
- `AI智能体实战工作坊学员作业手册` and `咨询类智能体通用问诊与诊断模板` → `交付运营与服务流程`.
- `企业知识库插件下一步优化方向`, `AI产品服务体系与选型`, `Codex个人与企业知识双库自动分流架构`, and deployment/test reports → `产品技术与解决方案`.
- `爆款短视频文案素材库：425条逐字稿索引与复用方法` → `品牌市场与增长`.
- Internal work meeting minutes → `组织管理与项目协作`, type `会议纪要`.
- External AI organization, management, data-governance, or Feishu courses → `行业研究与企业知识资产`, type `外部参考`, unless an explicit source proves adoption as an internal rule.
