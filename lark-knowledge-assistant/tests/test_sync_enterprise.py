from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bootstrap as BOOT  # noqa: E402

SCRIPT = ROOT / "scripts" / "sync_enterprise.py"
SPEC = importlib.util.spec_from_file_location("sync_enterprise", SCRIPT)
assert SPEC and SPEC.loader
SYNC = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = SYNC
SPEC.loader.exec_module(SYNC)


def flag(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


class FakeSyncRunner:
    def __init__(self, state: dict[str, object], manifest: dict[str, object]) -> None:
        self.state = state
        self.manifest = manifest
        self.calls: list[list[str]] = []
        enterprise = state["resources"]["wiki_spaces"]["enterprise"]
        first_category = next(iter(enterprise["categories"].values()))
        self.parent_token = first_category["node_token"]
        self.child = {
            "node_token": "wik-child-1",
            "obj_token": "doc-child-1",
            "obj_type": "docx",
            "title": "员工维护的产品手册",
            "has_child": False,
        }
        self.revision = 1
        self.versions = {1: "产品 Alpha 面向企业客户，当前版本提供标准交付流程。"}
        self.index_records: list[dict[str, object]] = []
        self.ledger_records: list[dict[str, object]] = []

    def add_revision(self, revision: int, content: str) -> None:
        self.revision = revision
        self.versions[revision] = content

    def fields_for_table(self, table_id: str) -> list[dict[str, str]]:
        for base in self.manifest["bases"]:
            for table in base["tables"]:
                state_table = self.state["resources"]["bases"][base["key"]]["tables"][table["key"]]
                if state_table["table_id"] == table_id:
                    return [
                        {"name": field["name"], "field_id": f"fld-{index}"}
                        for index, field in enumerate(table["fields"], start=1)
                    ]
        return []

    def table_records(self, table_id: str) -> list[dict[str, object]]:
        enterprise_table = self.state["resources"]["bases"]["enterprise_index"]["tables"]["index"]
        return self.index_records if table_id == enterprise_table["table_id"] else self.ledger_records

    def run(self, argv: list[str]) -> dict[str, object]:
        self.calls.append(list(argv))
        command = tuple(argv[:2])
        if command == ("auth", "status"):
            return {"verified": True, "identities": {"user": {"openId": "ou-owner"}}}
        if command == ("wiki", "+node-list"):
            return {"nodes": [self.child] if flag(argv, "--parent-node-token") == self.parent_token else []}
        if command == ("docs", "+history-list"):
            return {
                "entries": [{"revision_id": revision} for revision in sorted(self.versions)],
                "has_more": False,
            }
        if command == ("docs", "+fetch"):
            revision = int(flag(argv, "--revision-id")) if "--revision-id" in argv else self.revision
            return {"document": {
                "revision_id": revision,
                "content": self.versions[revision],
                "updated_by_name": "测试员工",
            }}
        if command == ("base", "+field-list"):
            return {"items": self.fields_for_table(flag(argv, "--table-id"))}
        if command == ("base", "+record-list"):
            records = self.table_records(flag(argv, "--table-id"))
            if "--filter-json" in argv:
                conditions = json.loads(flag(argv, "--filter-json"))["conditions"]
                records = [
                    record for record in records
                    if all(record["fields"].get(field) == value for field, _operator, value in conditions)
                ]
            offset = int(flag(argv, "--offset")) if "--offset" in argv else 0
            limit = int(flag(argv, "--limit"))
            return {"records": records[offset: offset + limit]}
        if command == ("base", "+record-upsert"):
            records = self.table_records(flag(argv, "--table-id"))
            fields = json.loads(flag(argv, "--json"))
            if "--record-id" in argv:
                record_id = flag(argv, "--record-id")
                record = next(record for record in records if record["record_id"] == record_id)
                record["fields"].update(fields)
                return {"record": record, "updated": True}
            record = {"record_id": f"rec-{len(records) + 1}", "fields": fields}
            records.append(record)
            return {"record": record, "created": True}
        raise AssertionError(f"unexpected command: {argv}")


class EnterpriseSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "instance.json"
        self.manifest = BOOT.load_json(ROOT / "references" / "bootstrap-schema.json")
        self.state = BOOT.make_state(self.manifest, "Test")
        self.state["status"] = "ready"
        self.state["owner_open_id"] = "ou-owner"
        self.state["auth"] = {"identity": "user", "verified": True, "open_id": "ou-owner"}
        counter = 0
        for space in self.state["resources"]["wiki_spaces"].values():
            counter += 1
            space["space_id"] = f"space-{counter}"
            for category in space["categories"].values():
                counter += 1
                category["node_token"] = f"wik-{counter}"
                category["obj_token"] = f"doc-{counter}"
                if "summary_record_id" in category:
                    category["summary_record_id"] = f"rec-summary-{counter}"
        for base in self.state["resources"]["bases"].values():
            counter += 1
            base["base_token"] = f"base-{counter}"
            for table in base["tables"].values():
                counter += 1
                table["table_id"] = f"tbl-{counter}"
        BOOT.atomic_write(self.config, self.state)
        self.runner = FakeSyncRunner(self.state, self.manifest)
        self.sync = SYNC.EnterpriseSynchronizer(
            self.manifest, self.state, self.config, self.runner
        )

    def pending(self, revision: str = "1") -> dict[str, object]:
        reviews = self.sync.list_reviews("pending")["reviews"]
        return next(review for review in reviews if str(review["revision_id"]) == revision)

    def approve_review(
        self, review: dict[str, object], knowledge_type: str = "产品文档"
    ) -> dict[str, object]:
        return self.sync.approve(
            str(review["node_token"]),
            str(review["revision_id"]),
            str(review["content_hash"]),
            knowledge_type,
        )

    def test_scan_queues_revision_without_writing_base(self) -> None:
        result = self.sync.scan()
        self.assertEqual(result["counts"]["pending_create"], 1)
        self.assertEqual(result["counts"]["pending_total"], 1)
        self.assertFalse(any(call[:2] == ["base", "+record-upsert"] for call in self.runner.calls))

    def test_instance_lock_rejects_overlapping_command(self) -> None:
        with SYNC.instance_lock(self.config):
            with self.assertRaisesRegex(SYNC.SyncFailure, "already running"):
                with SYNC.instance_lock(self.config):
                    pass

    def test_old_decided_reviews_are_pruned_but_pending_reviews_remain(self) -> None:
        reviews = self.sync.review_store()
        reviews["old-approved"] = {
            "review_id": "old-approved",
            "status": "approved",
            "decision_at": "2000-01-01T00:00:00+00:00",
        }
        reviews["old-pending"] = {
            "review_id": "old-pending",
            "status": "pending",
            "detected_at": "2000-01-01T00:00:00+00:00",
        }
        result = self.sync.scan()
        self.assertEqual(result["counts"]["pruned_reviews"], 1)
        self.assertNotIn("old-approved", reviews)
        self.assertIn("old-pending", reviews)

    def test_excessive_history_fails_closed(self) -> None:
        self.runner.versions = {
            revision: f"版本 {revision}" for revision in range(1, SYNC.MAX_HISTORY_REVISIONS_PER_DOCUMENT + 2)
        }
        self.runner.revision = max(self.runner.versions)
        with self.assertRaisesRegex(SYNC.SyncFailure, "history exceeds"):
            self.sync.scan()

    def test_explicit_exact_approval_creates_canonical_index(self) -> None:
        self.sync.scan()
        result = self.approve_review(self.pending())
        self.assertEqual(result["result"], "approved")
        self.assertEqual(len(self.runner.index_records), 1)
        fields = self.runner.index_records[0]["fields"]
        self.assertEqual(fields["文档版本"], "1")
        self.assertEqual(fields["内容指纹"], result["content_hash"])
        self.assertEqual(fields["知识类型"], "产品文档")
        self.assertEqual(result["knowledge_type"], "产品文档")
        self.assertEqual(fields["同步状态"], "已同步")
        self.assertEqual(self.runner.ledger_records[0]["fields"]["阶段"], "已完成")

    def test_new_document_approval_requires_explicit_knowledge_type(self) -> None:
        self.sync.scan()
        review = self.pending()
        with self.assertRaisesRegex(SYNC.SyncFailure, "knowledge type is required"):
            self.sync.approve(
                str(review["node_token"]),
                str(review["revision_id"]),
                str(review["content_hash"]),
            )
        self.assertEqual(len(self.runner.index_records), 0)
        self.assertEqual(len(self.runner.ledger_records), 0)

    def test_invalid_knowledge_type_is_rejected_before_write(self) -> None:
        self.sync.scan()
        with self.assertRaisesRegex(SYNC.SyncFailure, "knowledge type is required"):
            self.approve_review(self.pending(), "不存在的类型")
        self.assertEqual(len(self.runner.index_records), 0)
        self.assertEqual(len(self.runner.ledger_records), 0)

    def test_existing_document_approval_preserves_knowledge_type(self) -> None:
        self.sync.scan()
        self.approve_review(self.pending(), "流程SOP")
        self.runner.add_revision(2, "产品 Alpha 的标准交付流程已更新。")
        self.sync.scan()
        review = self.pending("2")
        result = self.sync.approve(
            str(review["node_token"]),
            str(review["revision_id"]),
            str(review["content_hash"]),
        )
        self.assertEqual(result["knowledge_type"], "流程SOP")
        self.assertEqual(self.runner.index_records[0]["fields"]["知识类型"], "流程SOP")

    def test_completed_remote_approval_reconciles_pending_local_state(self) -> None:
        self.sync.scan()
        review = self.pending()
        self.approve_review(review)
        review["status"] = "pending"
        review["decision_at"] = None
        result = self.approve_review(review)
        self.assertEqual(result["result"], "reconciled")
        self.assertEqual(review["status"], "approved")
        self.assertEqual(len(self.runner.index_records), 1)
        self.assertEqual(len(self.runner.ledger_records), 1)

    def test_completed_remote_approval_requires_matching_operation_id(self) -> None:
        self.sync.scan()
        review = self.pending()
        self.approve_review(review)
        review["status"] = "pending"
        self.runner.index_records[0]["fields"]["操作编号"] = "op-conflict"
        with self.assertRaisesRegex(SYNC.SyncFailure, "ledger does not match"):
            self.approve_review(review)

    def test_approval_readback_requires_matching_operation_id(self) -> None:
        self.sync.scan()
        review = self.pending()
        tampered = {
            "record_id": "rec-index",
            "fields": {
                "文档版本": str(review["revision_id"]),
                "内容指纹": str(review["content_hash"]),
                "操作编号": "op-conflict",
            },
        }
        with mock.patch.object(self.sync, "find_record_by_field", return_value=tampered):
            with self.assertRaisesRegex(SYNC.SyncFailure, "approved revision and operation"):
                self.approve_review(review)

    def test_shanghai_time_falls_back_when_tzdata_is_missing(self) -> None:
        with mock.patch.object(
            SYNC, "ZoneInfo", side_effect=SYNC.ZoneInfoNotFoundError("missing tzdata")
        ):
            rendered = SYNC.lark_time({"timezone": "Asia/Shanghai"})
        self.assertRegex(rendered, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_rescan_is_idempotent_and_does_not_publish(self) -> None:
        self.sync.scan()
        first_review_count = len(self.sync.review_store())
        result = self.sync.scan()
        self.assertEqual(result["counts"]["already_pending"], 1)
        self.assertEqual(len(self.sync.review_store()), first_review_count)
        self.assertEqual(len(self.runner.index_records), 0)

    def test_versions_older_than_canonical_are_not_requeued(self) -> None:
        self.runner.add_revision(2, "产品 Alpha 第二版，已经批准。")
        category = next(iter(
            self.state["resources"]["wiki_spaces"]["enterprise"]["categories"].values()
        ))["title"]
        approved = self.sync.fetch_snapshot({**self.runner.child, "category": category}, "2")
        self.runner.index_records.append({
            "record_id": "rec-approved",
            "fields": {
                "文档节点": approved.node_token,
                "文档版本": approved.revision_id,
                "内容指纹": approved.content_hash,
            },
        })
        result = self.sync.scan()
        self.assertEqual(result["counts"]["pending_total"], 0)
        self.assertEqual(result["counts"]["unchanged"], 1)

    def test_later_wrong_edit_cannot_replace_approved_revision(self) -> None:
        self.sync.scan()
        self.approve_review(self.pending("1"))
        canonical_id = self.runner.index_records[0]["record_id"]

        self.runner.add_revision(2, "产品 Alpha 的正确更新：交付流程增加复核步骤。")
        self.runner.add_revision(3, "错误更新：删除复核步骤。")
        result = self.sync.scan()
        self.assertEqual(result["counts"]["pending_update"], 2)
        self.assertEqual(self.runner.index_records[0]["fields"]["文档版本"], "1")

        wrong = self.pending("3")
        self.sync.reject(
            str(wrong["node_token"]), str(wrong["revision_id"]), str(wrong["content_hash"]),
            "后一次修改不正确",
        )
        self.assertEqual(self.runner.index_records[0]["fields"]["文档版本"], "1")

        correct = self.pending("2")
        self.approve_review(correct)
        self.assertEqual(len(self.runner.index_records), 1)
        self.assertEqual(self.runner.index_records[0]["record_id"], canonical_id)
        self.assertEqual(self.runner.index_records[0]["fields"]["文档版本"], "2")

    def test_index_drift_blocks_stale_approval(self) -> None:
        self.sync.scan()
        review = self.pending()
        self.runner.index_records.append({
            "record_id": "rec-external",
            "fields": {
                "文档节点": review["node_token"],
                "文档版本": "external",
                "内容指纹": "external-hash",
            },
        })
        with self.assertRaisesRegex(SYNC.SyncFailure, "changed after detection"):
            self.approve_review(review)
        self.assertEqual(self.runner.index_records[0]["fields"]["文档版本"], "external")
        self.assertEqual(len(self.runner.ledger_records), 0)

    def test_rescan_refreshes_baseline_after_drift(self) -> None:
        self.sync.scan()
        review = self.pending()
        self.runner.index_records.append({
            "record_id": "rec-external",
            "fields": {
                "文档节点": review["node_token"],
                "文档版本": "external",
                "内容指纹": "external-hash",
            },
        })
        self.sync.scan()
        refreshed = self.pending()
        self.approve_review(refreshed)
        self.assertEqual(self.runner.index_records[0]["fields"]["文档版本"], "1")

    def test_wrong_fingerprint_cannot_be_approved(self) -> None:
        self.sync.scan()
        review = self.pending()
        with self.assertRaisesRegex(SYNC.SyncFailure, "matching review"):
            self.sync.approve(str(review["node_token"]), "1", "0" * 64)
        self.assertEqual(len(self.runner.index_records), 0)

    def test_sensitive_content_is_not_queued_or_indexed(self) -> None:
        self.runner.versions[1] = "api_key = this-value-must-never-be-indexed"
        result = self.sync.scan()
        self.assertEqual(result["counts"]["blocked_sensitive"], 1)
        self.assertEqual(result["counts"]["pending_total"], 0)
        self.assertEqual(len(self.runner.index_records), 0)

    def test_legacy_apply_is_fail_closed(self) -> None:
        with self.assertRaisesRegex(SYNC.SyncFailure, "legacy apply is disabled"):
            self.sync.apply()

    def test_missing_source_is_reported_without_archiving(self) -> None:
        self.runner.child = {**self.runner.child, "node_token": ""}
        self.runner.index_records.append({
            "record_id": "rec-old",
            "fields": {"文档节点": "wik-missing", "保留状态": "保留"},
        })
        result = self.sync.scan()
        self.assertEqual(result["counts"]["missing_source"], 1)
        self.assertEqual(self.runner.index_records[0]["fields"]["保留状态"], "保留")


if __name__ == "__main__":
    unittest.main()
