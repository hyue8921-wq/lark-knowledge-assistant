#!/usr/bin/env python3
"""Validate the local skill contract without accessing Feishu.

The checks are deliberately deterministic so Phase A can be repeated after every
policy, schema, or packaging change.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def add(checks: list[Check], name: str, condition: bool, detail: str) -> None:
    checks.append(Check(name, bool(condition), detail))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("skill_dir", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    root = args.skill_dir.resolve()
    skill_path = root / "SKILL.md"
    config_path = root / "references" / "config.md"
    operations_path = root / "references" / "operations.md"
    acceptance_path = root / "references" / "acceptance-test-plan.md"
    agent_path = root / "agents" / "openai.yaml"
    id_script = root / "scripts" / "new_id.py"
    bootstrap_script = root / "scripts" / "bootstrap.py"
    bootstrap_reference = root / "references" / "bootstrap.md"
    bootstrap_schema = root / "references" / "bootstrap-schema.json"
    enterprise_sync_script = root / "scripts" / "sync_enterprise.py"
    enterprise_sync_reference = root / "references" / "enterprise-sync.md"
    checks: list[Check] = []

    required = [
        skill_path, config_path, operations_path, acceptance_path, agent_path, id_script,
        bootstrap_script, bootstrap_reference, bootstrap_schema,
        enterprise_sync_script, enterprise_sync_reference,
    ]
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    add(checks, "required_files", not missing, "missing=" + (", ".join(missing) if missing else "none"))
    if missing:
        return emit(checks, args.as_json)

    skill = read(skill_path)
    config = read(config_path)
    operations = read(operations_path)
    acceptance = read(acceptance_path)
    agent = read(agent_path)
    bootstrap = read(bootstrap_reference)
    schema = json.loads(read(bootstrap_schema))

    frontmatter = re.match(r"\A---\n(.*?)\n---\n", skill, re.DOTALL)
    keys = re.findall(r"^([a-z_]+):", frontmatter.group(1), re.MULTILINE) if frontmatter else []
    add(checks, "frontmatter", keys == ["name", "description"], f"keys={keys}")
    add(checks, "skill_name", "name: lark-knowledge-assistant" in skill, "folder and declared name agree")
    add(checks, "skill_length", len(skill.splitlines()) < 500, f"lines={len(skill.splitlines())}")
    add(checks, "bootstrap_routing", all(token in skill for token in [
        "scripts/bootstrap.py status", "scripts/bootstrap.py auth-check", "references/bootstrap.md",
        "not_configured", "repair_required",
    ]), "first-run and fail-closed routing present")

    referenced = set(re.findall(r"`((?:references|scripts)/[^` ]+)`", skill))
    missing_refs = sorted(item for item in referenced if not (root / item).is_file())
    add(checks, "referenced_resources", not missing_refs, "missing=" + (", ".join(missing_refs) if missing_refs else "none"))

    config_sections = [
        "## Capture mode", "## Personal", "## Enterprise", "## Unclassified inbox",
        "## Customer ownership map", "## Operation ledger", "## Retrieval guardrail",
    ]
    absent_sections = [item for item in config_sections if item not in config]
    add(checks, "config_sections", not absent_sections, "missing=" + (", ".join(absent_sections) if absent_sections else "none"))
    mode = re.search(r"Bootstrap default: `(manual|cautious|automatic)`", config)
    add(checks, "capture_mode", mode is not None, f"mode={mode.group(1) if mode else 'invalid'}")

    required_fields = [
        "事件编号", "事实状态", "时效状态", "信息来源", "生效时间", "失效时间",
        "最后确认时间", "替代记录", "保留状态", "操作编号", "幂等键", "批次编号",
    ]
    schema_text = json.dumps(schema, ensure_ascii=False)
    absent_fields = [field for field in required_fields if field not in config and field not in schema_text]
    add(checks, "governance_fields", not absent_fields, "missing=" + (", ".join(absent_fields) if absent_fields else "none"))

    operation_sections = list(range(1, 11))
    absent_ops = [str(number) for number in operation_sections if not re.search(rf"^## {number}\.", operations, re.MULTILINE)]
    add(checks, "operation_sections", not absent_ops, "missing=" + (", ".join(absent_ops) if absent_ops else "none"))

    space_count = len(schema.get("wiki_spaces", []))
    category_count = sum(len(item.get("categories", [])) for item in schema.get("wiki_spaces", []))
    base_count = len(schema.get("bases", []))
    table_count = sum(len(item.get("tables", [])) for item in schema.get("bases", []))
    add(checks, "bootstrap_schema", (space_count, category_count, base_count, table_count) == (2, 16, 3, 5),
        f"spaces={space_count}, categories={category_count}, bases={base_count}, tables={table_count}")
    ordered_wiki_titles = all(
        [category.get("wiki_title", "").split("｜", 1)[0] for category in space.get("categories", [])]
        == [str(index) for index in range(1, len(space.get("categories", [])) + 1)]
        and all(
            category.get("wiki_title", "").endswith(category.get("title", ""))
            for category in space.get("categories", [])
        )
        for space in schema.get("wiki_spaces", [])
    )
    add(checks, "wiki_category_order", ordered_wiki_titles,
        "numbered Wiki titles map one-to-one to semantic category titles")
    add(checks, "instance_isolation", all([
        schema.get("schema_version") == 4,
        schema.get("resource_owner") == "authenticated_user",
        schema.get("binding_policy") == "private_state_only",
        "only authoritative source" in skill,
        "Never fall back" in config,
        "immutable `owner_open_id`" in config,
        "AUTH_IDENTITY_MISMATCH" in skill,
    ]), "authenticated-user ownership and private-state-only binding enforced")
    add(checks, "bootstrap_safety", all(token in bootstrap for token in [
        "apply --confirm-create", "capture_mode=manual", "Never store access tokens",
        "atomic file replacement", "immutable `owner_open_id`", "bounded read retries",
    ]), "confirmation, privacy, fail-closed, and recovery rules present")
    enterprise_fields = {
        field["name"]
        for base in schema.get("bases", []) if base.get("key") == "enterprise_index"
        for table in base.get("tables", []) if table.get("key") == "index"
        for field in table.get("fields", [])
    }
    required_sync_fields = {
        "知识类型", "文档节点", "文档版本", "内容指纹", "同步状态", "最近同步时间", "最近修改人",
    }
    add(checks, "enterprise_sync_schema", required_sync_fields.issubset(enterprise_fields),
        "missing=" + ",".join(sorted(required_sync_fields.difference(enterprise_fields))))
    sync_reference = read(enterprise_sync_reference)
    sync_script_text = read(enterprise_sync_script)
    add(checks, "enterprise_sync_safety", all(token in sync_reference + sync_script_text for token in [
        "--confirm-approve", "owner_open_id", "blocked_sensitive", "missing_source",
        "history-list", "legacy apply is disabled", "内容指纹", "--knowledge-type",
        '"知识类型": selected_type', "baseline_knowledge_type",
    ]), "history capture, typed exact approval, stale-write, sensitive-content, and missing-source gates present")
    stale_runtime_claims = [
        "config.md contains real IDs",
        "production IDs in `config.md`",
        "with `references/config.md`",
    ]
    docs_text = "\n".join([acceptance, read(root / "references" / "quality-gates.md")])
    stale_hits = [claim for claim in stale_runtime_claims if claim in docs_text]
    add(checks, "runtime_config_docs", not stale_hits,
        f"stale_claims={stale_hits}")

    case_ids = re.findall(r"^\| (T[0-9]+[A-Z]?) \|", acceptance, re.MULTILINE)
    duplicates = sorted({case for case in case_ids if case_ids.count(case) > 1})
    expected = {"T00", "T01", "T02S", "T02", *(f"T{i:02d}" for i in range(3, 36))}
    missing_cases = sorted(expected.difference(case_ids))
    add(checks, "acceptance_cases", not duplicates and not missing_cases,
        f"count={len(case_ids)}, duplicates={duplicates}, missing={missing_cases}")
    add(checks, "acceptance_safety_gate", "Never execute acceptance cases against canonical" in acceptance,
        "canonical resources explicitly excluded")
    bootstrap_case_ids = re.findall(r"^\| (B[0-9]+) \|", acceptance, re.MULTILINE)
    add(checks, "bootstrap_acceptance", bootstrap_case_ids == [f"B{i:02d}" for i in range(1, 11)],
        f"cases={bootstrap_case_ids}")
    sync_case_ids = re.findall(r"^\| (S[0-9]+) \|", acceptance, re.MULTILINE)
    add(checks, "enterprise_sync_acceptance", sync_case_ids == [f"S{i:02d}" for i in range(1, 7)],
        f"cases={sync_case_ids}")

    add(checks, "agent_metadata", all(token in agent for token in [
        'display_name: "', 'short_description: "', 'default_prompt: "Use $lark-knowledge-assistant',
        "allow_implicit_invocation: true",
    ]), "required UI metadata and invocation policy present")

    prohibited = [r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", r"(?i)api[_-]?key\s*[:=]\s*['\"][^'\"]+"]
    scan_text = "\n".join([skill, config, operations, acceptance, agent])
    hits = [pattern for pattern in prohibited if re.search(pattern, scan_text)]
    add(checks, "credential_scan", not hits, f"matched_patterns={len(hits)}")

    instance_id_patterns = [
        r"\b(?:fld|tbl|rec|wik)(?=[A-Za-z0-9]{8,}\b)(?=[A-Za-z0-9]*[A-Z0-9])[A-Za-z0-9]+\b",
        r"\b\d{18,20}\b",
        r"https?://[^\s)`]*(?:feishu|larksuite)[^\s)`]*/(?:wiki|docx|base)/[A-Za-z0-9_-]{8,}",
    ]
    distributable_texts: list[str] = []
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".md", ".json", ".yaml", ".yml", ".py"}:
            distributable_texts.append(read(path))
    distributable = "\n".join(distributable_texts)
    instance_hits = [pattern for pattern in instance_id_patterns if re.search(pattern, distributable)]
    add(checks, "instance_identifier_scan", not instance_hits,
        f"matched_patterns={len(instance_hits)}")

    return emit(checks, args.as_json)


def emit(checks: list[Check], as_json: bool) -> int:
    passed = sum(check.passed for check in checks)
    payload = {
        "status": "pass" if passed == len(checks) else "fail",
        "passed": passed,
        "total": len(checks),
        "checks": [check.__dict__ for check in checks],
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for check in checks:
            print(f"{'PASS' if check.passed else 'FAIL'}\t{check.name}\t{check.detail}")
        print(f"SUMMARY\t{payload['status']}\t{passed}/{len(checks)}")
    return 0 if payload["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
