from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "bootstrap.py"
SPEC = importlib.util.spec_from_file_location("bootstrap", SCRIPT)
assert SPEC and SPEC.loader
BOOT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BOOT)


def flag(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


class FakeRunner:
    WRITE_COMMANDS = {
        ("wiki", "+space-create"),
        ("wiki", "+node-create"),
        ("base", "+base-create"),
        ("base", "+table-create"),
        ("base", "+record-batch-create"),
    }

    def __init__(
        self,
        fail_after_writes: int | None = None,
        auth_open_id: str = "ou-test-user",
        space_list_visibility_misses: int = 0,
        reverse_node_lists: bool = False,
    ) -> None:
        self.fail_after_writes = fail_after_writes
        self.auth_open_id = auth_open_id
        self.space_list_visibility_misses = space_list_visibility_misses
        self.reverse_node_lists = reverse_node_lists
        self.write_attempts = 0
        self.successful_writes = 0
        self.calls: list[list[str]] = []
        self.spaces: list[dict[str, str]] = []
        self.nodes: list[dict[str, str]] = []
        self.bases: list[dict[str, object]] = []

    def run(self, argv: list[str]) -> dict[str, object]:
        self.calls.append(list(argv))
        command = tuple(argv[:2])
        if command in self.WRITE_COMMANDS:
            self.write_attempts += 1
            if self.fail_after_writes is not None and self.write_attempts > self.fail_after_writes:
                raise BOOT.BootstrapFailure("SYNTHETIC_FAILURE", "simulated interruption")
            self.successful_writes += 1

        if command == ("auth", "status"):
            return {
                "verified": True,
                "identities": {"user": {"status": "valid", "open_id": self.auth_open_id}},
            }
        if command == ("wiki", "+space-list"):
            if self.space_list_visibility_misses:
                self.space_list_visibility_misses -= 1
                return {"items": []}
            return {"items": self.spaces}
        if command == ("wiki", "+space-create"):
            item = {
                "name": flag(argv, "--name"),
                "space_id": f"space-{len(self.spaces) + 1}",
            }
            self.spaces.append(item)
            return item
        if command == ("wiki", "+node-list"):
            space_id = flag(argv, "--space-id")
            nodes = [item for item in self.nodes if item["space_id"] == space_id]
            if self.reverse_node_lists:
                nodes = list(reversed(nodes))
            return {"data": {"nodes": nodes}}
        if command == ("wiki", "+node-create"):
            item = {
                "title": flag(argv, "--title"),
                "space_id": flag(argv, "--space-id"),
                "node_token": f"wik-{len(self.nodes) + 1}",
                "obj_token": f"doc-{len(self.nodes) + 1}",
            }
            self.nodes.append(item)
            return item
        if command == ("base", "+title-resolve"):
            title = flag(argv, "--title")
            return {"items": [item for item in self.bases if item["name"] == title]}
        if command == ("base", "+base-create"):
            base_number = len(self.bases) + 1
            table = {
                "name": flag(argv, "--table-name"),
                "table_id": f"tbl-{base_number}-1",
                "fields": [
                    {**field, "field_id": f"fld-{base_number}-1-{index}"}
                    for index, field in enumerate(json.loads(flag(argv, "--fields")), start=1)
                ],
                "records": [],
            }
            item = {
                "name": flag(argv, "--name"),
                "base_token": f"base-{base_number}",
                "table_id": table["table_id"],
                "tables": [table],
            }
            self.bases.append(item)
            return item
        if command == ("base", "+table-list"):
            base_token = flag(argv, "--base-token")
            base = next(item for item in self.bases if item["base_token"] == base_token)
            return {"items": base["tables"]}
        if command == ("base", "+table-create"):
            base_token = flag(argv, "--base-token")
            base = next(item for item in self.bases if item["base_token"] == base_token)
            tables = base["tables"]
            item = {
                "name": flag(argv, "--name"),
                "table_id": f"tbl-{len(self.bases)}-{len(tables) + 1}",
                "fields": [
                    {**field, "field_id": f"fld-{len(self.bases)}-{len(tables) + 1}-{index}"}
                    for index, field in enumerate(json.loads(flag(argv, "--fields")), start=1)
                ],
                "records": [],
            }
            tables.append(item)
            return item
        if command == ("base", "+base-get"):
            base_token = flag(argv, "--base-token")
            return next(item for item in self.bases if item["base_token"] == base_token)
        if command == ("base", "+field-list"):
            base_token = flag(argv, "--base-token")
            table_id = flag(argv, "--table-id")
            base = next(item for item in self.bases if item["base_token"] == base_token)
            table = next(item for item in base["tables"] if item["table_id"] == table_id)
            return {"items": table["fields"]}
        if command == ("base", "+record-list"):
            base_token = flag(argv, "--base-token")
            table_id = flag(argv, "--table-id")
            base = next(item for item in self.bases if item["base_token"] == base_token)
            table = next(item for item in base["tables"] if item["table_id"] == table_id)
            records = table["records"]
            if "--filter-json" in argv:
                condition = json.loads(flag(argv, "--filter-json"))["conditions"]
                records = [
                    record for record in records
                    if all(record["fields"].get(field) == value for field, operator, value in condition)
                ]
            return {"items": records}
        if command == ("base", "+record-batch-create"):
            base_token = flag(argv, "--base-token")
            table_id = flag(argv, "--table-id")
            base = next(item for item in self.bases if item["base_token"] == base_token)
            table = next(item for item in base["tables"] if item["table_id"] == table_id)
            record_ids = []
            for fields in json.loads(flag(argv, "--json"))["create_records"]:
                record_id = f"rec-{len(table['records']) + 1}"
                table["records"].append({"record_id": record_id, "fields": fields})
                record_ids.append(record_id)
            return {"record_id_list": record_ids}
        raise AssertionError(f"unexpected fake lark-cli command: {argv}")


class BootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "private" / "instance.json"
        self.manifest = BOOT.load_json(ROOT / "references" / "bootstrap-schema.json")

    def planned_state(self) -> dict[str, object]:
        state = BOOT.make_state(self.manifest, "Test")
        BOOT.atomic_write(self.config, state)
        return state

    def engine(
        self,
        state: dict[str, object],
        runner: FakeRunner,
    ) -> BOOT.BootstrapEngine:
        return BOOT.BootstrapEngine(
            self.manifest,
            state,
            self.config,
            runner,
            sleeper=lambda _seconds: None,
        )

    def test_plan_is_local_only_and_defaults_to_manual(self) -> None:
        state = self.planned_state()
        self.assertEqual(state["status"], "planned")
        self.assertEqual(state["capture_mode"], "manual")
        self.assertEqual(state["resource_owner"], "authenticated_user")
        self.assertEqual(state["binding_policy"], "private_state_only")
        self.assertEqual(state["enterprise_sync"]["mode"], "manual")
        self.assertTrue(self.config.is_file())
        self.assertEqual(len(state["resources"]["wiki_spaces"]), 2)
        self.assertEqual(len(state["resources"]["bases"]), 3)

    def test_plan_summary_lists_exact_categories_and_authorization(self) -> None:
        summary = BOOT.plan_summary(self.planned_state())
        self.assertEqual(summary["authorization_domains"], ["docs", "drive"])
        self.assertEqual(summary["personal_summary_record_count"], 8)
        self.assertEqual(sum(len(space["categories"]) for space in summary["wiki_spaces"]), 16)
        self.assertIn("自我认知与个人原则", {
            category["title"]
            for space in summary["wiki_spaces"]
            for category in space["categories"]
        })
        for space in summary["wiki_spaces"]:
            self.assertEqual(
                [category["wiki_title"].split("｜", 1)[0] for category in space["categories"]],
                [str(index) for index in range(1, 9)],
            )

    def test_taxonomy_separates_domains_from_knowledge_types(self) -> None:
        spaces = {space["key"]: space for space in self.manifest["wiki_spaces"]}
        self.assertEqual(len(spaces["personal"]["categories"]), 8)
        self.assertEqual(len(spaces["enterprise"]["categories"]), 8)
        self.assertNotIn("历史决策", {item["title"] for item in spaces["personal"]["categories"]})
        self.assertNotIn("成交案例", {item["title"] for item in spaces["enterprise"]["categories"]})

        bases = {base["key"]: base for base in self.manifest["bases"]}
        for base_key in ("personal_index", "enterprise_index"):
            fields = {field["name"]: field for field in bases[base_key]["tables"][0]["fields"]}
            type_options = {option["name"] for option in fields["知识类型"]["options"]}
            self.assertIn("决策记录", type_options)
            self.assertIn("案例复盘", type_options)
            self.assertIn("流程SOP", type_options)

    def test_missing_lark_cli_returns_actionable_error(self) -> None:
        with mock.patch.object(BOOT.subprocess, "run", side_effect=FileNotFoundError("missing")):
            with self.assertRaises(BOOT.BootstrapFailure) as raised:
                BOOT.SubprocessRunner(executable="missing-lark-cli").run(["auth", "status"])
        self.assertEqual(raised.exception.code, "CLI_NOT_FOUND")
        self.assertIn("LARK_CLI_PATH", str(raised.exception))

    def test_apply_cli_requires_explicit_confirmation(self) -> None:
        self.planned_state()
        result = BOOT.main([
            "apply", "--config", str(self.config),
            "--manifest", str(ROOT / "references" / "bootstrap-schema.json"),
            "--json",
        ])
        self.assertEqual(result, 2)

    def test_full_provision_and_rerun_are_idempotent(self) -> None:
        state = self.planned_state()
        runner = FakeRunner()
        engine = self.engine(state, runner)
        result = engine.provision()
        self.assertEqual(result["status"], "ready")
        self.assertTrue(BOOT.validate_state(result, self.manifest)["ok"])
        created_wiki_titles = [
            flag(call, "--title")
            for call in runner.calls
            if call[:2] == ["wiki", "+node-create"]
        ]
        self.assertEqual(
            created_wiki_titles,
            [
                category["wiki_title"]
                for space in self.manifest["wiki_spaces"]
                for category in space["categories"]
            ],
        )
        first_write_count = runner.successful_writes
        self.assertEqual(first_write_count, 31)

        resumed = BOOT.load_json(self.config)
        self.engine(resumed, runner).provision()
        self.assertEqual(runner.successful_writes, first_write_count)

    def test_live_validation_rejects_shuffled_wiki_category_order(self) -> None:
        state = self.planned_state()
        runner = FakeRunner(reverse_node_lists=True)
        with self.assertRaises(BOOT.BootstrapFailure) as raised:
            self.engine(state, runner).provision()
        self.assertEqual(raised.exception.code, "WIKI_CATEGORY_ORDER_MISMATCH")
        stored = BOOT.load_json(self.config)
        self.assertEqual(stored["status"], "repair_required")
        self.assertEqual(stored["last_error"]["code"], "WIKI_CATEGORY_ORDER_MISMATCH")
        self.assertIn("actual=", stored["last_error"]["message"])
        self.assertIn("expected=", stored["last_error"]["message"])

    def test_direct_items_accepts_current_wiki_nodes_envelope(self) -> None:
        nodes = [{"node_token": "wik-1", "title": "1｜示例"}]
        self.assertEqual(BOOT.direct_items({"data": {"nodes": nodes}}), nodes)

    def test_interruption_resumes_without_recreating_completed_resources(self) -> None:
        state = self.planned_state()
        runner = FakeRunner(fail_after_writes=4)
        engine = self.engine(state, runner)
        with self.assertRaises(BOOT.BootstrapFailure):
            engine.provision()
        interrupted = BOOT.load_json(self.config)
        self.assertEqual(interrupted["status"], "repair_required")
        completed_before_resume = runner.successful_writes

        runner.fail_after_writes = None
        runner.write_attempts = 0
        resumed = BOOT.load_json(self.config)
        result = self.engine(resumed, runner).provision()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(runner.successful_writes, 31)
        self.assertGreater(completed_before_resume, 0)

    def test_private_state_contains_no_credentials(self) -> None:
        state = self.planned_state()
        self.assertIsNone(BOOT.contains_prohibited_key(state))
        rendered = json.dumps(state, ensure_ascii=False).lower()
        for marker in ("access_token", "app_secret", "device_code", "verification_url"):
            self.assertNotIn(marker, rendered)

    def test_manifest_change_requires_explicit_migration(self) -> None:
        state = self.planned_state()
        changed = json.loads(json.dumps(self.manifest))
        changed["timezone"] = "UTC"
        with self.assertRaisesRegex(BOOT.BootstrapFailure, "explicit migration"):
            BOOT.ensure_manifest_state(state, changed)

    def test_live_calls_are_user_scoped_and_instance_bound(self) -> None:
        state = self.planned_state()
        suffix = state["instance_id"].replace("-", "")[:8]
        for group in ("wiki_spaces", "bases"):
            for resource in state["resources"][group].values():
                self.assertTrue(resource["name"].endswith("-" + suffix))

        runner = FakeRunner()
        result = self.engine(state, runner).provision()
        self.assertEqual(result["auth"]["open_id"], "ou-test-user")
        for argv in runner.calls:
            if argv[:2] != ["auth", "status"]:
                self.assertIn("--as", argv)
                self.assertEqual(flag(argv, "--as"), "user")

    def test_owner_identity_is_immutable(self) -> None:
        state = self.planned_state()
        self.engine(state, FakeRunner(auth_open_id="ou-owner")).auth_check()
        bound = BOOT.load_json(self.config)
        self.assertEqual(bound["owner_open_id"], "ou-owner")

        with self.assertRaisesRegex(BOOT.BootstrapFailure, "different Feishu user"):
            self.engine(bound, FakeRunner(auth_open_id="ou-other")).auth_check()
        unchanged = BOOT.load_json(self.config)
        self.assertEqual(unchanged["owner_open_id"], "ou-owner")
        self.assertEqual(unchanged["auth"]["open_id"], "ou-owner")

    def test_recovery_waits_for_eventual_visibility_before_recreating(self) -> None:
        state = self.planned_state()
        target = state["resources"]["wiki_spaces"]["personal"]
        target["create_attempted_at"] = BOOT.utc_now()
        BOOT.atomic_write(self.config, state)
        runner = FakeRunner(space_list_visibility_misses=2)
        runner.spaces.append({"name": target["name"], "space_id": "space-existing"})

        self.engine(state, runner).ensure_space(self.manifest["wiki_spaces"][0])

        self.assertEqual(target["space_id"], "space-existing")
        self.assertEqual(
            sum(call[:2] == ["wiki", "+space-list"] for call in runner.calls),
            3,
        )
        self.assertFalse(any(call[:2] == ["wiki", "+space-create"] for call in runner.calls))

    def test_ready_instance_allows_supported_capture_modes(self) -> None:
        state = self.planned_state()
        result = self.engine(state, FakeRunner()).provision()
        for mode in ("manual", "cautious", "automatic"):
            result["capture_mode"] = mode
            self.assertTrue(BOOT.validate_state(result, self.manifest)["ok"])


if __name__ == "__main__":
    unittest.main()
