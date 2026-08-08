#!/usr/bin/env python3
"""Plan and provision a private Feishu knowledge-assistant instance.

The default command path is local-only. Live Feishu creation is available only
through apply --confirm-create and checkpoints every successful resource.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol, TypeVar


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "references" / "bootstrap-schema.json"
PRIVATE_ENV = "LARK_KNOWLEDGE_ASSISTANT_CONFIG"
SCHEMA_VERSION = 4
RECOVERY_LOOKUP_ATTEMPTS = 3
RECOVERY_LOOKUP_DELAY_SECONDS = 1.0
PROHIBITED_PRIVATE_KEYS = {
    "access_token", "refresh_token", "app_secret", "password",
    "session_cookie", "cookie", "device_code", "verification_url",
}
T = TypeVar("T")


class BootstrapFailure(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class Runner(Protocol):
    def run(self, argv: list[str]) -> dict[str, Any]:
        ...


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_config_path() -> Path:
    explicit = os.environ.get(PRIVATE_ENV)
    if explicit:
        return Path(explicit).expanduser()
    codex_root = os.environ.get("CODEX_HOME")
    if codex_root:
        return Path(codex_root) / "state" / "lark-knowledge-assistant" / "instance.json"
    return Path.home() / ".codex" / "state" / "lark-knowledge-assistant" / "instance.json"


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BootstrapFailure("NOT_CONFIGURED", f"private instance file not found: {path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BootstrapFailure("INVALID_CONFIG", f"cannot read private instance file: {exc}") from exc
    if not isinstance(value, dict):
        raise BootstrapFailure("INVALID_CONFIG", "private instance root must be a JSON object")
    return value


def manifest_digest(manifest: dict[str, Any]) -> str:
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    descriptor, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
        if os.name != "nt":
            path.chmod(0o600)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def unwrap(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("ok") is False:
        error = payload.get("error") or {}
        raise BootstrapFailure(
            str(error.get("subtype") or error.get("type") or "CLI_ERROR").upper(),
            str(error.get("message") or "lark-cli returned an error"),
        )
    data = payload.get("data")
    return data if payload.get("ok") is True and isinstance(data, dict) else payload


def parse_cli_json(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if not stripped:
        raise BootstrapFailure("EMPTY_CLI_RESPONSE", "lark-cli returned no JSON")
    try:
        value = json.loads(stripped)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    for line in reversed(stripped.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise BootstrapFailure("INVALID_CLI_RESPONSE", "lark-cli output did not contain a JSON object")


class SubprocessRunner:
    def __init__(self, executable: str | None = None) -> None:
        default = "lark-cli.cmd" if platform.system() == "Windows" else "lark-cli"
        self.executable = executable or os.environ.get("LARK_CLI_PATH") or default

    def run(self, argv: list[str]) -> dict[str, Any]:
        env = dict(os.environ)
        env["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
        env["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
        try:
            completed = subprocess.run(
                [self.executable, *argv],
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
                env=env,
            )
        except FileNotFoundError as exc:
            raise BootstrapFailure(
                "CLI_NOT_FOUND",
                "lark-cli executable was not found; install/configure lark-cli or set LARK_CLI_PATH",
            ) from exc
        except OSError as exc:
            raise BootstrapFailure("CLI_START_FAILED", f"cannot start lark-cli: {exc}") from exc
        stream = completed.stdout if completed.returncode == 0 else completed.stderr
        payload = parse_cli_json(stream)
        if completed.returncode != 0:
            error = payload.get("error") or {}
            raise BootstrapFailure(
                str(error.get("subtype") or error.get("type") or "CLI_ERROR").upper(),
                str(error.get("message") or f"lark-cli exited with {completed.returncode}"),
            )
        return unwrap(payload)


def iter_dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from iter_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_dicts(child)


def first_value(payload: dict[str, Any], names: tuple[str, ...]) -> Any:
    for item in iter_dicts(payload):
        for name in names:
            if item.get(name) not in (None, ""):
                return item[name]
    return None


def exact_matches(payload: dict[str, Any], expected: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    seen: set[int] = set()
    for item in iter_dicts(payload):
        if item.get("name") == expected or item.get("title") == expected:
            marker = id(item)
            if marker not in seen:
                seen.add(marker)
                matches.append(item)
    return matches


def unique_match(payload: dict[str, Any], expected: str, resource_type: str) -> dict[str, Any] | None:
    matches = exact_matches(payload, expected)
    if len(matches) > 1:
        raise BootstrapFailure(
            "AMBIGUOUS_EXISTING_RESOURCE",
            f"multiple exact {resource_type} matches found for {expected!r}",
        )
    return matches[0] if matches else None


def resource_name(prefix: str, label: str, suffix: str) -> str:
    clean_prefix = prefix.strip()
    if not clean_prefix:
        raise BootstrapFailure("INVALID_PREFIX", "resource prefix cannot be blank")
    return f"{clean_prefix}{label}-{suffix}"


def make_state(manifest: dict[str, Any], prefix: str) -> dict[str, Any]:
    instance_id = str(uuid.uuid4())
    suffix = instance_id.replace("-", "")[:8]
    resources: dict[str, Any] = {"wiki_spaces": {}, "bases": {}}
    for spec in manifest["wiki_spaces"]:
        resources["wiki_spaces"][spec["key"]] = {
            "name": resource_name(prefix, spec["name"], suffix),
            "description": spec["description"],
            "space_id": None,
            "categories": {
                category["key"]: {
                    "title": category["title"],
                    "wiki_title": category.get("wiki_title", category["title"]),
                    "node_token": None,
                    "obj_token": None,
                }
                for category in spec["categories"]
            },
        }
        if spec["key"] == "personal":
            for category in resources["wiki_spaces"][spec["key"]]["categories"].values():
                category["summary_record_id"] = None
    for spec in manifest["bases"]:
        resources["bases"][spec["key"]] = {
            "name": resource_name(prefix, spec["name"], suffix),
            "base_token": None,
            "tables": {
                table["key"]: {
                    "name": table["name"],
                    "table_id": None,
                    "field_count": len(table["fields"]),
                    "fields": {},
                }
                for table in spec["tables"]
            },
        }
    now = utc_now()
    return {
        "schema_version": SCHEMA_VERSION,
        "manifest_digest": manifest_digest(manifest),
        "instance_id": instance_id,
        "resource_owner": "authenticated_user",
        "binding_policy": "private_state_only",
        "owner_open_id": None,
        "status": "planned",
        "capture_mode": "manual",
        "resource_prefix": prefix.strip(),
        "timezone": manifest.get("timezone", "Asia/Shanghai"),
        "authorization_domains": manifest.get("authorization_domains", []),
        "created_at": now,
        "updated_at": now,
        "auth": {"identity": "user", "verified": False, "verified_at": None, "open_id": None},
        "enterprise_sync": {
            "mode": "manual",
            "last_scan_at": None,
            "last_apply_at": None,
            "last_result": None,
        },
        "resources": resources,
        "last_error": None,
    }


def ensure_manifest_state(state: dict[str, Any], manifest: dict[str, Any]) -> None:
    if state.get("schema_version") != SCHEMA_VERSION:
        raise BootstrapFailure("UNSUPPORTED_STATE_SCHEMA", "private instance schema version is unsupported")
    if state.get("manifest_digest") != manifest_digest(manifest):
        raise BootstrapFailure(
            "MANIFEST_CHANGED",
            "bootstrap resource schema changed; an explicit migration is required",
        )


def contains_prohibited_key(value: Any) -> str | None:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in PROHIBITED_PRIVATE_KEYS:
                return str(key)
            hit = contains_prohibited_key(child)
            if hit:
                return hit
    elif isinstance(value, list):
        for child in value:
            hit = contains_prohibited_key(child)
            if hit:
                return hit
    return None


class BootstrapEngine:
    def __init__(
        self,
        manifest: dict[str, Any],
        state: dict[str, Any],
        config_path: Path,
        runner: Runner,
        sleeper: Callable[[float], None] = time.sleep,
        recovery_attempts: int = RECOVERY_LOOKUP_ATTEMPTS,
        recovery_delay_seconds: float = RECOVERY_LOOKUP_DELAY_SECONDS,
    ) -> None:
        self.manifest = manifest
        self.state = state
        self.config_path = config_path
        self.runner = runner
        self.sleeper = sleeper
        self.recovery_attempts = max(1, recovery_attempts)
        self.recovery_delay_seconds = max(0.0, recovery_delay_seconds)

    def checkpoint(self) -> None:
        self.state["updated_at"] = utc_now()
        atomic_write(self.config_path, self.state)

    def auth_check(self) -> dict[str, Any]:
        payload = self.runner.run(["auth", "status", "--json", "--verify"])
        verified_values = [
            item.get("verified") for item in iter_dicts(payload) if "verified" in item
        ]
        verified = any(value is True for value in verified_values)
        open_id = first_value(payload, ("open_id", "openId", "user_open_id"))
        if not verified:
            self.state["auth"] = {
                "identity": "user",
                "verified": False,
                "verified_at": None,
                "open_id": None,
            }
            self.checkpoint()
            raise BootstrapFailure(
                "AUTH_REQUIRED",
                "verified Feishu user login is required; follow lark-shared split-flow authentication",
            )
        if not open_id:
            raise BootstrapFailure(
                "AUTH_IDENTITY_UNAVAILABLE",
                "verified Feishu login did not expose a stable user open_id; do not bind resources",
            )
        current_open_id = str(open_id)
        owner_open_id = self.state.get("owner_open_id")
        if owner_open_id and owner_open_id != current_open_id:
            raise BootstrapFailure(
                "AUTH_IDENTITY_MISMATCH",
                "the private instance is bound to a different Feishu user",
            )
        if not owner_open_id:
            self.state["owner_open_id"] = current_open_id
        self.state["auth"] = {
            "identity": "user",
            "verified": True,
            "verified_at": utc_now(),
            "open_id": current_open_id,
        }
        self.checkpoint()
        return self.state["auth"]

    def recovery_lookup(self, lookup: Callable[[], T | None]) -> T | None:
        for attempt in range(self.recovery_attempts):
            result = lookup()
            if result:
                return result
            if attempt + 1 < self.recovery_attempts and self.recovery_delay_seconds:
                self.sleeper(self.recovery_delay_seconds)
        return None

    def recover_unique(
        self,
        argv: list[str],
        expected: str,
        resource_type: str,
    ) -> dict[str, Any] | None:
        return self.recovery_lookup(
            lambda: unique_match(self.runner.run(argv), expected, resource_type)
        )

    def provision(self) -> dict[str, Any]:
        if self.state.get("status") != "ready" and self.state.get("capture_mode") != "manual":
            raise BootstrapFailure(
                "INVALID_BOOTSTRAP_CAPTURE_MODE",
                "a new or incomplete instance must remain in manual capture mode",
            )
        self.auth_check()
        self.state["status"] = "provisioning"
        self.state["last_error"] = None
        self.checkpoint()
        try:
            for spec in self.manifest["wiki_spaces"]:
                self.ensure_space(spec)
                for category in spec["categories"]:
                    self.ensure_category(spec["key"], category)
            for spec in self.manifest["bases"]:
                self.ensure_base(spec)
                for table in spec["tables"]:
                    self.ensure_table(spec, table)
            self.ensure_personal_summary_records()
            live_issues = validate_live_state(self.state, self.manifest, self.runner)
            if live_issues:
                error_code = (
                    "WIKI_CATEGORY_ORDER_MISMATCH"
                    if any(issue.startswith("Wiki category order mismatch:") for issue in live_issues)
                    else "LIVE_VALIDATION_FAILED"
                )
                raise BootstrapFailure(
                    error_code,
                    "; ".join(live_issues),
                )
            self.state["status"] = "ready"
            self.state["last_error"] = None
            self.checkpoint()
            return self.state
        except Exception as exc:
            self.state["status"] = "repair_required"
            self.state["last_error"] = {
                "code": exc.code if isinstance(exc, BootstrapFailure) else "UNEXPECTED_ERROR",
                "message": str(exc),
                "at": utc_now(),
            }
            self.checkpoint()
            raise

    def ensure_space(self, spec: dict[str, Any]) -> None:
        target = self.state["resources"]["wiki_spaces"][spec["key"]]
        if target.get("space_id"):
            return
        existing = None
        if target.get("create_attempted_at"):
            existing = self.recover_unique([
                "wiki", "+space-list", "--as", "user", "--page-all", "--page-limit", "0", "--json",
            ], target["name"], "Wiki space")
        else:
            target["create_attempted_at"] = utc_now()
            self.checkpoint()
        if existing:
            space_id = first_value(existing, ("space_id", "id"))
        else:
            created = self.runner.run([
                "wiki", "+space-create", "--as", "user",
                "--name", target["name"], "--description", target["description"], "--json",
            ])
            space_id = first_value(created, ("space_id", "id"))
        if not space_id:
            raise BootstrapFailure("MISSING_SPACE_ID", f"no space_id returned for {target['name']}")
        target["space_id"] = str(space_id)
        self.checkpoint()

    def ensure_category(self, space_key: str, category: dict[str, Any]) -> None:
        space = self.state["resources"]["wiki_spaces"][space_key]
        target = space["categories"][category["key"]]
        if target.get("node_token"):
            return
        existing = None
        if target.get("create_attempted_at"):
            existing = self.recover_unique([
                "wiki", "+node-list", "--as", "user", "--space-id", space["space_id"],
                "--page-all", "--page-limit", "0", "--json",
            ], target["wiki_title"], "Wiki node")
        else:
            target["create_attempted_at"] = utc_now()
            self.checkpoint()
        if existing:
            node_token = first_value(existing, ("node_token",))
            obj_token = first_value(existing, ("obj_token",))
        else:
            created = self.runner.run([
                "wiki", "+node-create", "--as", "user", "--space-id", space["space_id"],
                "--obj-type", "docx", "--title", target["wiki_title"], "--json",
            ])
            node_token = first_value(created, ("node_token",))
            obj_token = first_value(created, ("obj_token",))
        if not node_token or not obj_token:
            raise BootstrapFailure("MISSING_NODE_ID", f"node identifiers missing for {target['title']}")
        target["node_token"] = str(node_token)
        target["obj_token"] = str(obj_token)
        self.checkpoint()

    def ensure_base(self, spec: dict[str, Any]) -> None:
        target = self.state["resources"]["bases"][spec["key"]]
        if target.get("base_token"):
            return
        existing = None
        if target.get("create_attempted_at"):
            existing = self.recover_unique([
                "base", "+title-resolve", "--as", "user", "--title", target["name"], "--json",
            ], target["name"], "Base")
        else:
            target["create_attempted_at"] = utc_now()
            self.checkpoint()
        if existing:
            base_token = first_value(existing, ("base_token", "app_token", "token"))
            table_id = first_value(existing, ("table_id",))
        else:
            first_table = spec["tables"][0]
            created = self.runner.run([
                "base", "+base-create", "--as", "user", "--name", target["name"],
                "--time-zone", self.state["timezone"],
                "--table-name", first_table["name"],
                "--fields", json.dumps(first_table["fields"], ensure_ascii=False, separators=(",", ":")),
                "--json",
            ])
            base_token = first_value(created, ("base_token", "app_token", "token"))
            table_id = first_value(created, ("table_id",))
        if not base_token:
            raise BootstrapFailure("MISSING_BASE_TOKEN", f"no base token returned for {target['name']}")
        target["base_token"] = str(base_token)
        if table_id:
            first_key = spec["tables"][0]["key"]
            target["tables"][first_key]["table_id"] = str(table_id)
        self.checkpoint()

    def ensure_table(self, base_spec: dict[str, Any], table_spec: dict[str, Any]) -> None:
        base = self.state["resources"]["bases"][base_spec["key"]]
        target = base["tables"][table_spec["key"]]
        if target.get("table_id"):
            return
        existing = None
        if target.get("create_attempted_at"):
            existing = self.recover_unique([
                "base", "+table-list", "--as", "user", "--base-token", base["base_token"],
                "--limit", "100", "--json",
            ], target["name"], "Base table")
        else:
            target["create_attempted_at"] = utc_now()
            self.checkpoint()
        if existing:
            table_id = first_value(existing, ("table_id", "id"))
        else:
            created = self.runner.run([
                "base", "+table-create", "--as", "user", "--base-token", base["base_token"],
                "--name", target["name"],
                "--fields", json.dumps(table_spec["fields"], ensure_ascii=False, separators=(",", ":")),
                "--json",
            ])
            table_id = first_value(created, ("table_id", "id"))
        if not table_id:
            raise BootstrapFailure("MISSING_TABLE_ID", f"no table_id returned for {target['name']}")
        target["table_id"] = str(table_id)
        self.checkpoint()

    def ensure_personal_summary_records(self) -> None:
        personal_space = self.state["resources"]["wiki_spaces"]["personal"]
        personal_base = self.state["resources"]["bases"]["personal_index"]
        table = personal_base["tables"]["index"]
        for category in personal_space["categories"].values():
            if category.get("summary_record_id"):
                continue
            matches = []
            if category.get("summary_create_attempted_at"):
                record_filter = {
                    "logic": "and",
                    "conditions": [
                        ["知识标题", "==", category["title"]],
                        ["个人分类", "==", category["title"]],
                    ],
                }
                def lookup_summary() -> list[dict[str, Any]] | None:
                    found: list[dict[str, Any]] = []
                    listed = self.runner.run([
                        "base", "+record-list", "--as", "user",
                        "--base-token", personal_base["base_token"],
                        "--table-id", table["table_id"],
                        "--filter-json", json.dumps(record_filter, ensure_ascii=False, separators=(",", ":")),
                        "--limit", "200", "--json",
                    ])
                    for item in direct_items(listed):
                        fields = item.get("fields") if isinstance(item.get("fields"), dict) else item
                        if (
                            fields.get("知识标题") == category["title"]
                            and fields.get("个人分类") == category["title"]
                        ):
                            found.append(item)
                    return found or None

                matches = self.recovery_lookup(lookup_summary) or []
            else:
                category["summary_create_attempted_at"] = utc_now()
                self.checkpoint()
            if len(matches) > 1:
                raise BootstrapFailure(
                    "AMBIGUOUS_SUMMARY_RECORD",
                    f"multiple personal summary records found for {category['title']}",
                )
            if matches:
                record_id = first_value(matches[0], ("record_id", "id"))
            else:
                fields = {
                    "知识标题": category["title"],
                    "个人分类": category["title"],
                    "摘要": f"{category['title']}的当前汇总入口",
                    "状态": "待确认",
                    "事实状态": "待补充",
                    "时效状态": "有效期未知",
                    "保留状态": "保留",
                    "来源类型": "文字",
                }
                created = self.runner.run([
                    "base", "+record-batch-create", "--as", "user",
                    "--base-token", personal_base["base_token"],
                    "--table-id", table["table_id"],
                    "--json", json.dumps(
                        {"create_records": [fields]},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                ])
                record_id = first_value(created, ("record_id", "id"))
                if not record_id:
                    record_ids = first_value(created, ("record_id_list",))
                    if isinstance(record_ids, list) and record_ids:
                        record_id = record_ids[0]
            if not record_id:
                raise BootstrapFailure(
                    "MISSING_SUMMARY_RECORD_ID",
                    f"no summary record ID returned for {category['title']}",
                )
            category["summary_record_id"] = str(record_id)
            self.checkpoint()


def plan_summary(state: dict[str, Any]) -> dict[str, Any]:
    spaces = state["resources"]["wiki_spaces"]
    bases = state["resources"]["bases"]
    return {
        "status": state["status"],
        "instance_id": state["instance_id"],
        "capture_mode": state["capture_mode"],
        "enterprise_sync_mode": (state.get("enterprise_sync") or {}).get("mode"),
        "authorization_domains": state.get("authorization_domains", []),
        "personal_summary_record_count": len(spaces["personal"]["categories"]),
        "config_path": None,
        "wiki_spaces": [
            {
                "key": key,
                "name": value["name"],
                "category_count": len(value["categories"]),
                "categories": [
                    {
                        "key": category_key,
                        "title": category["title"],
                        "wiki_title": category["wiki_title"],
                    }
                    for category_key, category in value["categories"].items()
                ],
            }
            for key, value in spaces.items()
        ],
        "bases": [
            {
                "key": key,
                "name": value["name"],
                "tables": [
                    {
                        "key": table_key,
                        "name": table["name"],
                        "field_count": table["field_count"],
                    }
                    for table_key, table in value["tables"].items()
                ],
            }
            for key, value in bases.items()
        ],
    }


def validate_state(state: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    ensure_manifest_state(state, manifest)
    issues: list[str] = []
    prohibited = contains_prohibited_key(state)
    if prohibited:
        issues.append(f"prohibited private key present: {prohibited}")
    if state.get("capture_mode") not in {"manual", "cautious", "automatic"}:
        issues.append("capture_mode must be manual, cautious, or automatic")
    if (state.get("enterprise_sync") or {}).get("mode") not in {"manual", "automatic"}:
        issues.append("enterprise_sync.mode must be manual or automatic")
    if state.get("resource_owner") != "authenticated_user":
        issues.append("resource_owner must be authenticated_user")
    if state.get("binding_policy") != "private_state_only":
        issues.append("binding_policy must be private_state_only")
    if state.get("status") == "ready":
        owner_open_id = state.get("owner_open_id")
        auth_open_id = (state.get("auth") or {}).get("open_id")
        if not owner_open_id:
            issues.append("ready instance is missing owner_open_id")
        if auth_open_id and owner_open_id != auth_open_id:
            issues.append("authenticated user does not match owner_open_id")
    instance_id = str(state.get("instance_id") or "")
    try:
        expected_suffix = uuid.UUID(instance_id).hex[:8]
    except (ValueError, AttributeError):
        expected_suffix = ""
        issues.append("instance_id must be a UUID")
    for spec in manifest["wiki_spaces"]:
        space = state["resources"]["wiki_spaces"].get(spec["key"], {})
        if expected_suffix and not str(space.get("name") or "").endswith("-" + expected_suffix):
            issues.append(f"Wiki space is not bound to this instance: {spec['key']}")
        if not space.get("space_id"):
            issues.append(f"missing Wiki space: {spec['key']}")
        for category in spec["categories"]:
            item = space.get("categories", {}).get(category["key"], {})
            if not item.get("node_token") or not item.get("obj_token"):
                issues.append(f"missing Wiki category: {spec['key']}.{category['key']}")
            if spec["key"] == "personal" and not item.get("summary_record_id"):
                issues.append(f"missing personal summary record: {category['key']}")
    for spec in manifest["bases"]:
        base = state["resources"]["bases"].get(spec["key"], {})
        if expected_suffix and not str(base.get("name") or "").endswith("-" + expected_suffix):
            issues.append(f"Base is not bound to this instance: {spec['key']}")
        if not base.get("base_token"):
            issues.append(f"missing Base: {spec['key']}")
        for table in spec["tables"]:
            item = base.get("tables", {}).get(table["key"], {})
            if not item.get("table_id"):
                issues.append(f"missing table: {spec['key']}.{table['key']}")
            if item.get("field_count") != len(table["fields"]):
                issues.append(f"field count mismatch: {spec['key']}.{table['key']}")
            if state.get("status") == "ready":
                configured_fields = item.get("fields") or {}
                missing_field_ids = [
                    field["name"] for field in table["fields"]
                    if not configured_fields.get(field["name"], {}).get("field_id")
                ]
                if missing_field_ids:
                    issues.append(
                        f"missing field IDs: {spec['key']}.{table['key']}="
                        + ",".join(missing_field_ids)
                    )
    if state.get("status") == "ready" and issues:
        issues.append("state reports ready but required resources are incomplete")
    return {
        "ok": not issues,
        "status": state.get("status"),
        "instance_id": state.get("instance_id"),
        "issues": issues,
    }


def direct_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    for item in iter_dicts(payload):
        for key in ("items", "nodes", "records"):
            values = item.get(key)
            if isinstance(values, list) and all(isinstance(value, dict) for value in values):
                return values
    return []


def field_names(payload: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for item in direct_items(payload):
        name = item.get("name") or item.get("field_name")
        if isinstance(name, str):
            names.add(name)
    return names


def validate_live_state(
    state: dict[str, Any],
    manifest: dict[str, Any],
    runner: Runner,
) -> list[str]:
    issues: list[str] = []
    for spec in manifest["wiki_spaces"]:
        space = state["resources"]["wiki_spaces"][spec["key"]]
        listed = runner.run([
            "wiki", "+node-list", "--as", "user", "--space-id", space["space_id"],
            "--page-all", "--page-limit", "0", "--json",
        ])
        nodes = direct_items(listed)
        by_token = {str(item.get("node_token")): item for item in nodes if item.get("node_token")}
        expected_tokens = [
            str(space["categories"][category["key"]]["node_token"])
            for category in spec["categories"]
        ]
        expected_token_set = set(expected_tokens)
        actual_tokens = [
            str(item.get("node_token"))
            for item in nodes
            if str(item.get("node_token")) in expected_token_set
        ]
        for category in spec["categories"]:
            expected = space["categories"][category["key"]]
            actual = by_token.get(str(expected["node_token"]))
            if not actual or actual.get("title") != expected["wiki_title"]:
                issues.append(f"Wiki node read-back mismatch: {spec['key']}.{category['key']}")
        if (
            len(actual_tokens) == len(expected_tokens)
            and set(actual_tokens) == expected_token_set
            and actual_tokens != expected_tokens
        ):
            title_by_token = {
                str(item.get("node_token")): str(item.get("title") or "")
                for item in nodes
                if item.get("node_token")
            }
            actual_titles = [title_by_token[token] for token in actual_tokens]
            expected_titles = [
                space["categories"][category["key"]]["wiki_title"]
                for category in spec["categories"]
            ]
            issues.append(
                f"Wiki category order mismatch: {spec['key']} "
                f"actual={actual_titles!r} expected={expected_titles!r}"
            )

    for spec in manifest["bases"]:
        base = state["resources"]["bases"][spec["key"]]
        runner.run([
            "base", "+base-get", "--as", "user", "--base-token", base["base_token"], "--json",
        ])
        listed = runner.run([
            "base", "+table-list", "--as", "user", "--base-token", base["base_token"],
            "--limit", "100", "--json",
        ])
        tables = direct_items(listed)
        by_id = {str(item.get("table_id") or item.get("id")): item for item in tables}
        for table_spec in spec["tables"]:
            expected = base["tables"][table_spec["key"]]
            actual = by_id.get(str(expected["table_id"]))
            if not actual or actual.get("name") != expected["name"]:
                issues.append(f"Base table read-back mismatch: {spec['key']}.{table_spec['key']}")
                continue
            fields = runner.run([
                "base", "+field-list", "--as", "user",
                "--base-token", base["base_token"], "--table-id", expected["table_id"],
                "--limit", "200", "--json",
            ])
            missing = sorted(
                {item["name"] for item in table_spec["fields"]}.difference(field_names(fields))
            )
            field_map: dict[str, dict[str, Any]] = {}
            for field in direct_items(fields):
                name = field.get("name") or field.get("field_name")
                field_id = field.get("field_id") or field.get("id")
                if isinstance(name, str) and field_id:
                    field_map[name] = {
                        "field_id": str(field_id),
                        "type": field.get("type") or field.get("ui_type"),
                    }
            expected["fields"] = field_map
            if missing:
                issues.append(
                    f"Base fields missing: {spec['key']}.{table_spec['key']}={','.join(missing)}"
                )

    personal = state["resources"]["bases"]["personal_index"]
    table = personal["tables"]["index"]
    records = runner.run([
        "base", "+record-list", "--as", "user",
        "--base-token", personal["base_token"], "--table-id", table["table_id"],
        "--limit", "200", "--json",
    ])
    record_ids = {
        str(item.get("record_id") or item.get("id"))
        for item in direct_items(records)
        if item.get("record_id") or item.get("id")
    }
    for key, category in state["resources"]["wiki_spaces"]["personal"]["categories"].items():
        if str(category.get("summary_record_id")) not in record_ids:
            issues.append(f"personal summary record read-back mismatch: {key}")
    return issues


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", type=Path, default=default_config_path())
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--json", action="store_true", dest="as_json")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="create or display a local-only resource plan")
    add_common(plan)
    plan.add_argument("--prefix", default="Codex")
    status = commands.add_parser("status", help="read the private instance status")
    add_common(status)
    auth = commands.add_parser("auth-check", help="verify Feishu user authentication")
    add_common(auth)
    auth.add_argument("--lark-cli")
    apply = commands.add_parser("apply", help="create or resume Feishu resources")
    add_common(apply)
    apply.add_argument("--lark-cli")
    apply.add_argument("--confirm-create", action="store_true")
    validate = commands.add_parser("validate", help="validate private configuration completeness")
    add_common(validate)
    validate.add_argument("--live", action="store_true")
    validate.add_argument("--lark-cli")
    return parser


def emit(payload: dict[str, Any], as_json: bool) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        manifest = load_json(args.manifest)
        if args.command == "status" and not args.config.is_file():
            emit({"status": "not_configured", "config_path": str(args.config)}, args.as_json)
            return 0
        if args.command == "plan":
            if args.config.is_file():
                state = load_json(args.config)
                ensure_manifest_state(state, manifest)
            else:
                state = make_state(manifest, args.prefix)
                atomic_write(args.config, state)
            summary = plan_summary(state)
            summary["config_path"] = str(args.config)
            emit(summary, args.as_json)
            return 0
        state = load_json(args.config)
        ensure_manifest_state(state, manifest)
        if args.command == "status":
            emit({
                "status": state.get("status"),
                "instance_id": state.get("instance_id"),
                "capture_mode": state.get("capture_mode"),
                "resource_owner": state.get("resource_owner"),
                "binding_policy": state.get("binding_policy"),
                "owner_bound": bool(state.get("owner_open_id")),
                "config_path": str(args.config),
                "last_error": state.get("last_error"),
            }, args.as_json)
            return 0
        if args.command == "validate":
            result = validate_state(state, manifest)
            if args.live and result["ok"]:
                runner = SubprocessRunner(args.lark_cli)
                engine = BootstrapEngine(manifest, state, args.config, runner)
                engine.auth_check()
                result["live_issues"] = validate_live_state(state, manifest, runner)
                result["ok"] = not result["live_issues"]
                engine.checkpoint()
            result["config_path"] = str(args.config)
            emit(result, args.as_json)
            return 0 if result["ok"] else 1
        runner = SubprocessRunner(args.lark_cli)
        engine = BootstrapEngine(manifest, state, args.config, runner)
        if args.command == "auth-check":
            emit({"ok": True, "auth": engine.auth_check(), "config_path": str(args.config)}, args.as_json)
            return 0
        if args.command == "apply":
            if not args.confirm_create:
                raise BootstrapFailure(
                    "CONFIRM_CREATE_REQUIRED",
                    "apply creates Feishu resources; rerun only after explicit user approval with --confirm-create",
                )
            result = engine.provision()
            validation = validate_state(result, manifest)
            validation["config_path"] = str(args.config)
            emit(validation, args.as_json)
            return 0 if validation["ok"] else 1
        raise BootstrapFailure("UNKNOWN_COMMAND", str(args.command))
    except BootstrapFailure as exc:
        payload = {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
