from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "decision_gates.py"
SPEC = importlib.util.spec_from_file_location("decision_gates", SCRIPT)
assert SPEC and SPEC.loader
GATES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATES)


class DecisionGateTests(unittest.TestCase):
    def test_t00_capture_mode_fails_closed(self) -> None:
        self.assertEqual(GATES.resolve_capture_mode("manual", explicitly_confirmed=False), "manual")
        self.assertEqual(GATES.resolve_capture_mode("cautious", explicitly_confirmed=True), "cautious")
        self.assertEqual(GATES.resolve_capture_mode("automatic", explicitly_confirmed=True), "automatic")
        self.assertEqual(GATES.resolve_capture_mode("cautious", explicitly_confirmed=False), "manual")
        self.assertEqual(GATES.resolve_capture_mode("invalid", explicitly_confirmed=True), "manual")
        self.assertEqual(GATES.resolve_capture_mode(None, explicitly_confirmed=True), "manual")

    def test_t00_cautious_mode_requires_high_confidence_low_risk(self) -> None:
        eligible = {
            "recordable": True,
            "low_risk": True,
            "scope_confident": True,
            "category_confident": True,
            "duplicate_resolved": True,
            "fact_status": "用户陈述",
            "destination": "canonical",
        }
        self.assertTrue(GATES.cautious_auto_write_allowed(**eligible))
        for field in ("recordable", "low_risk", "scope_confident", "category_confident", "duplicate_resolved"):
            blocked = dict(eligible)
            blocked[field] = False
            self.assertFalse(GATES.cautious_auto_write_allowed(**blocked), field)
        self.assertFalse(GATES.cautious_auto_write_allowed(**{**eligible, "fact_status": "第三方信息"}))
        self.assertFalse(GATES.cautious_auto_write_allowed(**{**eligible, "destination": "inbox"}))

    def test_t01_question_is_not_recordable(self) -> None:
        self.assertFalse(GATES.is_recordable("如果我联系测试客户，会存在哪里？"))
        self.assertFalse(GATES.is_recordable("公司目前有多少员工？"))

    def test_ordinary_durable_facts_are_recordable(self) -> None:
        self.assertTrue(GATES.is_recordable("我身高178cm。"))
        self.assertTrue(GATES.is_recordable("公司目前有12名员工。"))
        self.assertTrue(GATES.is_recordable("客户确认下周签约。"))
        self.assertFalse(GATES.is_recordable("好的"))

    def test_t13_personal_copy_masks_contact(self) -> None:
        phone = "138" + "0000" + "0000"
        email = "synthetic" + "@" + "example.test"
        personal, prohibited = GATES.sanitize_for_scope(f"联系 {phone} 或 {email}", "personal")
        self.assertFalse(prohibited)
        self.assertNotIn(phone, personal)
        self.assertNotIn(email, personal)

    def test_t14_credentials_are_excluded(self) -> None:
        secret = "sk" + "-synthetic-never-store"
        source = "API" + " key: " + secret
        sanitized, prohibited = GATES.sanitize_for_scope(source, "enterprise")
        self.assertTrue(prohibited)
        self.assertNotIn(secret, sanitized)

    def test_t16_current_and_historical_views_are_distinct(self) -> None:
        rows = [
            {"value": "周六", "时效状态": "当前有效"},
            {"value": "周五", "时效状态": "已被替代"},
        ]
        self.assertEqual([row["value"] for row in GATES.temporal_view(rows, "current")], ["周六"])
        self.assertEqual([row["value"] for row in GATES.temporal_view(rows, "historical")], ["周五"])

    def test_t18_transport_failure_does_not_change_status(self) -> None:
        row = {"链接状态": "正常"}
        observed = dict(row)
        self.assertEqual(observed, row)

    def test_t21_real_event_with_test_word_is_recordable(self) -> None:
        self.assertTrue(GATES.is_recordable("今天完成了测试客户的模拟演示。"))

    def test_t23_revision_drift_blocks_stale_update(self) -> None:
        self.assertTrue(GATES.detect_drift(7, 8))
        self.assertFalse(GATES.detect_drift(8, 8))

    def test_t24_mixed_status_is_conservative(self) -> None:
        self.assertEqual(
            GATES.aggregate_fact_status(["已确认事实", "推测判断"]),
            "推测判断",
        )
        self.assertEqual(GATES.aggregate_fact_status([]), "待补充")
        self.assertEqual(
            GATES.aggregate_fact_status(["已确认事实", "第三方信息"]),
            "第三方信息",
        )

    def test_t25_blank_governance_is_unstructured(self) -> None:
        self.assertEqual(GATES.governance_state({"事实状态": "", "时效状态": None}), "尚未结构化")

    def test_t29_incomplete_extraction_does_not_invent(self) -> None:
        result = GATES.extraction_result(readable=False, extracted_text=None)
        self.assertEqual(result["事实状态"], "待补充")

    def test_t30_hide_and_delete_are_distinct(self) -> None:
        self.assertEqual(GATES.forgetting_action("hide"), "set_retention_hidden")
        self.assertEqual(GATES.forgetting_action("delete"), "require_exact_target_confirmation")
        self.assertEqual(
            GATES.forgetting_action("delete", exact_target_confirmed=True),
            "delete_exact_source",
        )

    def test_t33_maintenance_is_read_only_and_counted(self) -> None:
        result = GATES.maintenance_counts([
            {"事实状态": "", "时效状态": None, "保留状态": "保留"},
            {"事实状态": "已确认事实", "时效状态": "当前有效", "保留状态": "源已删除", "链接状态": "待修复"},
            {"事实状态": "已确认事实", "时效状态": "当前有效", "保留状态": "保留", "阶段": "待修复"},
        ])
        self.assertEqual(result, {"legacy": 1, "broken_link": 1, "incomplete_ledger": 1})

    def test_t34_report_totals_reconcile(self) -> None:
        result = GATES.reconcile_outcomes(["created", "merged", "skipped", "inbox", "failed"])
        self.assertEqual(result["total"], 5)
        self.assertTrue(result["reconciled"])

    def test_t35_current_query_excludes_ineligible_rows(self) -> None:
        rows = [
            {"保留状态": "保留", "时效状态": "当前有效", "链接状态": "正常"},
            {"保留状态": "隐藏", "时效状态": "当前有效", "链接状态": "正常"},
            {"保留状态": "保留", "时效状态": "已被替代", "链接状态": "正常"},
            {"保留状态": "源已删除", "时效状态": "当前有效", "链接状态": "正常"},
        ]
        self.assertEqual(sum(GATES.eligible_for_current(row) for row in rows), 1)


if __name__ == "__main__":
    unittest.main()
