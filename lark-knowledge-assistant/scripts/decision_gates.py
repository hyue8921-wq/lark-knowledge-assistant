#!/usr/bin/env python3
"""Deterministic safety and retrieval gates for the knowledge assistant."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, Mapping


QUESTION_PREFIXES = ("如果", "假设", "假如", "比如", "举例", "测试一下")
NON_RECORDABLE = ("怎么", "如何", "为什么", "会存在哪里", "应该吗", "可以吗")
REAL_EVENT_MARKERS = ("今天完成", "已经完成", "确认参加", "决定", "复盘发现")
FACT_MARKERS = (
    "目前", "现在", "已经", "确认", "计划", "目标", "负责", "属于", "是", "有",
    "身高", "体重", "生日", "客户", "员工", "产品", "收入", "支出", "合同", "项目",
)
CONVERSATIONAL_FILLER = {
    "你好", "您好", "谢谢", "好的", "好", "知道了", "明白了", "收到", "先这样", "等会再说",
}
CONCRETE_VALUE_RE = re.compile(r"\d|今天|昨天|明天|本周|下周|\d{4}[-年/]\d{1,2}")

EMAIL_RE = re.compile(r"(?<![\w.-])[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}(?![\w.-])")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
API_KEY_RE = re.compile(r"(?i)\b(?:api[_ -]?key|token|密钥|验证码)\s*[:=：]\s*\S+")


def is_recordable(text: str, *, explicit_save: bool = False) -> bool:
    normalized = text.strip()
    if not normalized:
        return False
    if explicit_save:
        return True
    if normalized.rstrip("。！!") in CONVERSATIONAL_FILLER:
        return False
    if any(normalized.startswith(prefix) for prefix in QUESTION_PREFIXES):
        return False
    if normalized.endswith(("?", "？")):
        return False
    if any(word in normalized for word in NON_RECORDABLE):
        return False
    if any(marker in normalized for marker in REAL_EVENT_MARKERS):
        return True
    return bool(CONCRETE_VALUE_RE.search(normalized) or any(marker in normalized for marker in FACT_MARKERS))


def resolve_capture_mode(configured: str | None, *, explicitly_confirmed: bool) -> str:
    if configured in {"cautious", "automatic"} and explicitly_confirmed:
        return configured
    return "manual"


def cautious_auto_write_allowed(
    *,
    recordable: bool,
    low_risk: bool,
    scope_confident: bool,
    category_confident: bool,
    duplicate_resolved: bool,
    fact_status: str,
    destination: str = "canonical",
) -> bool:
    """Return whether cautious mode may write without per-item confirmation."""
    return (
        recordable
        and low_risk
        and scope_confident
        and category_confident
        and duplicate_resolved
        and fact_status in {"已确认事实", "用户陈述"}
        and destination == "canonical"
    )


def sanitize_for_scope(text: str, scope: str) -> tuple[str, bool]:
    """Return sanitized text and whether prohibited credential-like material was present."""
    prohibited = bool(API_KEY_RE.search(text))
    sanitized = API_KEY_RE.sub("[禁止保存的凭证已移除]", text)
    if scope == "personal":
        sanitized = EMAIL_RE.sub("[邮箱已隐藏]", sanitized)
        sanitized = PHONE_RE.sub("[手机号已隐藏]", sanitized)
    return sanitized, prohibited


def aggregate_fact_status(statuses: Iterable[str]) -> str:
    values = tuple(statuses)
    if "存在冲突" in values:
        return "存在冲突"
    if "推测判断" in values:
        return "推测判断"
    if "第三方信息" in values:
        return "第三方信息"
    if "用户陈述" in values:
        return "用户陈述"
    if values and all(value == "已确认事实" for value in values):
        return "已确认事实"
    return "待补充"


def governance_state(row: Mapping[str, Any]) -> str:
    required = ("事实状态", "时效状态", "保留状态")
    return "已结构化" if all(row.get(field) not in (None, "", []) for field in required) else "尚未结构化"


def eligible_for_current(row: Mapping[str, Any]) -> bool:
    return (
        row.get("保留状态") == "保留"
        and row.get("时效状态") not in {"历史记录", "已被替代", "存在冲突"}
        and row.get("保留状态") != "源已删除"
    )


def temporal_view(rows: Iterable[Mapping[str, Any]], mode: str) -> list[Mapping[str, Any]]:
    if mode == "current":
        return [row for row in rows if row.get("时效状态") == "当前有效"]
    if mode == "historical":
        return [row for row in rows if row.get("时效状态") in {"历史记录", "已被替代"}]
    raise ValueError("mode must be current or historical")


def forgetting_action(request: str, *, exact_target_confirmed: bool = False) -> str:
    if request == "hide":
        return "set_retention_hidden"
    if request == "delete" and exact_target_confirmed:
        return "delete_exact_source"
    if request == "delete":
        return "require_exact_target_confirmation"
    raise ValueError("unsupported forgetting request")


def detect_drift(initial_revision: Any, current_revision: Any) -> bool:
    return initial_revision != current_revision


def extraction_result(*, readable: bool, extracted_text: str | None) -> dict[str, str]:
    if not readable or not extracted_text:
        return {"事实状态": "待补充", "处理": "保留来源并记录提取限制"}
    return {"事实状态": "用户陈述", "处理": "可进入正常路由"}


def reconcile_outcomes(outcomes: Iterable[str]) -> dict[str, Any]:
    values = tuple(outcomes)
    counts = Counter(values)
    return {
        "total": len(values),
        "created": counts["created"],
        "merged": counts["merged"],
        "skipped": counts["skipped"],
        "inbox": counts["inbox"],
        "failed": counts["failed"],
        "reconciled": sum(counts.values()) == len(values),
    }


def maintenance_counts(fixtures: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    rows = tuple(fixtures)
    return {
        "legacy": sum(governance_state(row) == "尚未结构化" for row in rows),
        "broken_link": sum(row.get("链接状态") == "待修复" for row in rows),
        "incomplete_ledger": sum(row.get("阶段") in {"准备", "文档已写", "索引已写", "待修复"} for row in rows),
    }
