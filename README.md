# 飞书双库知识助手（Codex Skill）

这是一个可安装到 Codex 的 Skill。首次使用时，Codex 会检查当前用户的飞书授权；未授权时会引导用户打开飞书授权链接或二维码。授权完成且用户确认创建计划后，Skill 才会在该用户自己的飞书中创建：

- 个人知识库及按 `1｜…` 至 `8｜…` 编号的 8 个领域分类节点
- 企业知识库及按 `1｜…` 至 `8｜…` 编号的 8 个领域分类节点
- 个人与企业知识索引 Base
- 待分类收件箱、客户归属关系和操作日志

仓库不包含开发者的知识内容、飞书资源 ID、访问令牌或实例配置。每位用户的资源绑定只保存在其本机私有状态中。

## 前置条件

- Codex
- Python 3.10 或更高版本
- 已安装并可调用的 `lark-cli`
- 能够完成飞书用户授权的账号

资源创建使用当前授权用户身份。Skill 不会使用发布者的个人知识库或企业知识库。

## 安装到 Codex

将本仓库中的 `lark-knowledge-assistant/` 文件夹安装为 Codex Skill。可以让 Codex 使用 Skill Installer 从以下 GitHub 目录安装：

```text
https://github.com/<你的账号>/<仓库名>/tree/main/lark-knowledge-assistant
```

也可以下载仓库后，把 `lark-knowledge-assistant/` 复制到 Codex 的 Skills 目录。重新打开 Codex 会话后使用它。

## 第一次使用

对 Codex 说：

```text
使用 lark-knowledge-assistant 初始化我的飞书个人和企业知识库。
```

Codex 将按以下顺序执行：

1. 检查是否已有当前用户的私有实例。
2. 检查飞书用户授权；缺失时请求 `docs` 与 `drive` 业务域，展示飞书授权页面上的具体权限并等待用户完成。
3. 生成只读创建计划，展示将创建的知识库、分类、Base、表和字段数量。
4. 等待用户明确确认。
5. 在当前用户自己的飞书中创建资源。
6. 回读校验节点标题和实际目录顺序，并把资源 ID 写入仓库之外的本机私有实例文件。若飞书返回的顺序不是 `1` 至 `8`，安装保持为待修复状态，不会误报成功。

授权和资源创建不是静默操作：用户必须亲自核对并完成飞书授权，再明确同意创建计划。身份检查不会修改飞书资源，但会在本机私有状态中永久绑定首次验证成功的 `open_id`，防止另一个账号接管该实例。

## 升级现有实例

旧版 14 节点实例不能通过重新初始化直接覆盖。让 Codex 按 `references/taxonomy-migration.md` 先盘点旧分类与现有索引、生成迁移计划并等待明确确认；迁移完成并回读验证前，不删除旧分类节点。

## 员工编辑企业知识库

员工可以在飞书企业 Wiki 文档中直接编辑。编辑形成工作版本，不会自动覆盖助手使用的正式版本。管理员扫描历史后，需要批准明确的文档节点、版本号和 SHA-256 内容指纹，企业索引才会更新。

每个私有实例只能运行一个同步主机。普通员工应只编辑企业 Wiki；企业索引和治理 Base 仅由同步器或受控管理员写入。

## 本地验证

```powershell
python lark-knowledge-assistant/scripts/validate_skill_contract.py lark-knowledge-assistant
python -m unittest discover -s lark-knowledge-assistant/tests -v
python lark-knowledge-assistant/scripts/run_phase_a.py
```

这些命令不会创建或修改飞书资源。真实初始化和线上验收必须由测试用户使用自己的飞书账号完成。

## 隐私边界

- 不要提交 `instance.json`、授权二维码、`.env` 或线上验收产物。
- 不要把真实个人/企业知识内容作为仓库示例。
- 不要复制其他用户的私有实例配置。
- 删除、权限变更和正式资源迁移需要单独明确确认。

## License

[MIT](LICENSE)
