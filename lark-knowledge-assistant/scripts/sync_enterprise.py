#!/usr/bin/env python3
"""Review employee-edited enterprise Wiki revisions before indexing them.

Scanning stores a private, local review queue and never mutates a Base. Only an
explicit approval of an exact node, revision, and content fingerprint may write
the enterprise index and operation ledger. The legacy apply path is disabled.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import bootstrap as boot
import new_id


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "references" / "bootstrap-schema.json"
MAX_WIKI_NODES = 1000
PAGE_SIZE = 200
MAX_HISTORY_REVISIONS_PER_DOCUMENT = 500
MAX_REVIEW_ITEMS = 5000
REVIEW_RETENTION_DAYS = 90
REQUIRED_INDEX_FIELDS = {
    "知识标题", "企业分类", "知识类型", "摘要", "关键词", "飞书文档链接", "状态",
    "文档节点", "文档版本", "内容指纹", "同步状态", "最近同步时间",
    "最近修改人", "信息来源", "操作编号", "来源类型", "链接状态", "最近核验时间",
}
REQUIRED_LEDGER_FIELDS = {
    "操作编号", "幂等键", "操作类型", "目标范围", "阶段", "文档标识",
    "索引记录ID", "请求摘要", "错误说明", "重试次数", "开始时间", "完成时间",
}
SENSITIVE_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", re.I),
    re.compile(r"\b(?:access[_-]?token|refresh[_-]?token|app[_-]?secret|api[_-]?key|password)\b\s*[:=]", re.I),
    re.compile(r"\b(?:sk|ak)[-_][A-Za-z0-9]{16,}\b"),
]
STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "into", "以及", "一个",
    "我们", "你们", "他们", "进行", "相关", "内容", "企业", "文档", "知识",
}


class Runner(Protocol):
    def run(self, argv: list[str]) -> dict[str, Any]:
        ...


class SyncFailure(RuntimeError):
    pass


@contextmanager
def instance_lock(config_path: Path):
    """Hold a non-blocking OS lock for one private instance command."""
    lock_path = config_path.with_suffix(config_path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.touch(exist_ok=True)
    handle = lock_path.open("r+b")
    locked = False
    try:
        if lock_path.stat().st_size == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError as exc:
            raise SyncFailure(
                "another enterprise synchronization command is already running for this instance"
            ) from exc
        yield
    finally:
        if locked:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


@dataclass
class DocumentSnapshot:
    node_token: str
    obj_token: str
    title: str
    category: str
    revision_id: str
    content_hash: str
    summary: str
    keywords: str
    url: str
    modified_by: str
    blocked_reason: str | None = None


def extract_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        for key in ("nodes", "records", "items", "entries"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        for value in payload.values():
            items = extract_items(value)
            if items:
                return items
    return []


def record_fields(record: dict[str, Any]) -> dict[str, Any]:
    value = record.get("fields")
    return value if isinstance(value, dict) else record


def first_scalar(payload: Any, names: tuple[str, ...]) -> str:
    if isinstance(payload, dict):
        for name in names:
            value = payload.get(name)
            if isinstance(value, (str, int, float)) and str(value):
                return str(value)
        for value in payload.values():
            found = first_scalar(value, names)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = first_scalar(value, names)
            if found:
                return found
    return ""


def plain_text(content: str) -> str:
    value = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", content)
    value = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[`*_>#|~-]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def make_summary(content: str, limit: int = 240) -> str:
    text = plain_text(content)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def make_keywords(content: str, limit: int = 8) -> str:
    text = plain_text(content).lower()
    candidates = re.findall(r"[a-z][a-z0-9_-]{2,}|[\u4e00-\u9fff]{2,8}", text)
    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for index, token in enumerate(candidates):
        if token in STOPWORDS or token.isdigit():
            continue
        counts[token] = counts.get(token, 0) + 1
        first_seen.setdefault(token, index)
    ranked = sorted(counts, key=lambda token: (-counts[token], first_seen[token], token))
    return "、".join(ranked[:limit])


def sensitive_reason(content: str) -> str | None:
    for pattern in SENSITIVE_PATTERNS:
        if pattern.search(content):
            return "credential-like content detected"
    return None


def lark_time(state: dict[str, Any]) -> str:
    zone_name = state.get("timezone") or "Asia/Shanghai"
    try:
        zone = ZoneInfo(zone_name)
    except ZoneInfoNotFoundError as exc:
        if zone_name != "Asia/Shanghai":
            raise SyncFailure(f"timezone data unavailable for {zone_name}") from exc
        zone = timezone(timedelta(hours=8))
    return datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S")


def new_operation_id() -> str:
    return f"{new_id.PREFIXES['operation']}-{new_id.new_ulid()}"


def revision_is_older(candidate: str, approved: str) -> bool:
    try:
        return int(candidate) < int(approved)
    except (TypeError, ValueError):
        return False


class EnterpriseSynchronizer:
    def __init__(
        self,
        manifest: dict[str, Any],
        state: dict[str, Any],
        config_path: Path,
        runner: Runner,
        max_nodes: int = MAX_WIKI_NODES,
    ) -> None:
        self.manifest = manifest
        self.state = state
        self.config_path = config_path
        self.runner = runner
        self.max_nodes = max_nodes

    @property
    def enterprise_space(self) -> dict[str, Any]:
        return self.state["resources"]["wiki_spaces"]["enterprise"]

    @property
    def enterprise_table(self) -> tuple[dict[str, Any], dict[str, Any]]:
        base = self.state["resources"]["bases"]["enterprise_index"]
        return base, base["tables"]["index"]

    @property
    def ledger_table(self) -> tuple[dict[str, Any], dict[str, Any]]:
        base = self.state["resources"]["bases"]["governance"]
        return base, base["tables"]["ledger"]

    @property
    def knowledge_types(self) -> set[str]:
        for base in self.manifest.get("bases", []):
            if base.get("key") != "enterprise_index":
                continue
            for table in base.get("tables", []):
                if table.get("key") != "index":
                    continue
                for field in table.get("fields", []):
                    if field.get("name") == "知识类型":
                        return {
                            str(option.get("name"))
                            for option in field.get("options", [])
                            if option.get("name")
                        }
        raise SyncFailure("enterprise knowledge type options are missing from the manifest")

    def authenticate(self) -> None:
        boot.BootstrapEngine(
            self.manifest, self.state, self.config_path, self.runner
        ).auth_check()

    def list_children(self, parent_node_token: str) -> list[dict[str, Any]]:
        payload = self.runner.run([
            "wiki", "+node-list", "--as", "user",
            "--space-id", self.enterprise_space["space_id"],
            "--parent-node-token", parent_node_token,
            "--page-all", "--page-limit", "0", "--json",
        ])
        return extract_items(payload)

    def wiki_documents(self) -> list[dict[str, Any]]:
        documents: list[dict[str, Any]] = []
        seen: set[str] = set()
        for category in self.enterprise_space["categories"].values():
            queue = self.list_children(category["node_token"])
            while queue:
                node = queue.pop(0)
                token = str(node.get("node_token") or "")
                if not token or token in seen:
                    continue
                seen.add(token)
                if len(seen) > self.max_nodes:
                    raise SyncFailure(f"enterprise Wiki exceeds max_nodes={self.max_nodes}")
                node["category"] = category["title"]
                if node.get("obj_type") == "docx" and node.get("obj_token"):
                    documents.append(node)
                if node.get("has_child"):
                    for child in self.list_children(token):
                        child["category"] = category["title"]
                        queue.append(child)
        return documents

    def fetch_snapshot(
        self,
        node: dict[str, Any],
        revision_id: str | None = None,
    ) -> DocumentSnapshot:
        argv = [
            "docs", "+fetch", "--as", "user", "--doc", str(node["obj_token"]),
            "--doc-format", "markdown", "--detail", "simple", "--json",
        ]
        if revision_id is not None:
            argv.extend(["--revision-id", revision_id])
        payload = self.runner.run(argv)
        document = payload.get("document") if isinstance(payload.get("document"), dict) else payload
        content = str(document.get("content") or "")
        revision = str(document.get("revision_id") or document.get("revisionId") or "")
        if not revision:
            raise SyncFailure(f"missing revision_id for node {node['node_token']}")
        if revision_id is not None and revision != str(revision_id):
            raise SyncFailure(
                f"requested revision {revision_id} but Feishu returned {revision} "
                f"for node {node['node_token']}"
            )
        title = str(node.get("title") or first_scalar(document, ("title",)) or "未命名文档")
        url = str(node.get("url") or f"https://feishu.cn/wiki/{node['node_token']}")
        return DocumentSnapshot(
            node_token=str(node["node_token"]),
            obj_token=str(node["obj_token"]),
            title=title,
            category=str(node["category"]),
            revision_id=revision,
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            summary=make_summary(content),
            keywords=make_keywords(content),
            url=url,
            modified_by=first_scalar(
                document,
                ("updated_by_name", "last_editor_name", "updated_by", "last_editor", "modifier_name"),
            ),
            blocked_reason=sensitive_reason(content),
        )

    def history_revision_ids(self, obj_token: str) -> list[str]:
        revisions: list[str] = []
        page_token = ""
        for _page in range(100):
            argv = [
                "docs", "+history-list", "--as", "user", "--doc", obj_token,
                "--page-size", "20", "--json",
            ]
            if page_token:
                argv.extend(["--page-token", page_token])
            payload = self.runner.run(argv)
            for entry in extract_items(payload):
                revision = str(entry.get("revision_id") or entry.get("revisionId") or "")
                if revision and revision not in revisions:
                    revisions.append(revision)
                    if len(revisions) > MAX_HISTORY_REVISIONS_PER_DOCUMENT:
                        raise SyncFailure(
                            f"document history exceeds {MAX_HISTORY_REVISIONS_PER_DOCUMENT} revisions"
                        )
            if not bool(payload.get("has_more")):
                return revisions
            page_token = str(payload.get("page_token") or "")
            if not page_token:
                raise SyncFailure("document history reported has_more without page_token")
        raise SyncFailure("document history pagination exceeded 100 pages")

    @staticmethod
    def review_id(snapshot: DocumentSnapshot) -> str:
        value = f"{snapshot.node_token}:{snapshot.revision_id}:{snapshot.content_hash}"
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]

    def review_store(self) -> dict[str, dict[str, Any]]:
        sync_state = self.state.setdefault("enterprise_sync", {})
        reviews = sync_state.setdefault("reviews", {})
        if not isinstance(reviews, dict):
            raise SyncFailure("enterprise_sync.reviews must be an object")
        return reviews

    def prune_reviews(self) -> int:
        reviews = self.review_store()
        cutoff = datetime.now(timezone.utc) - timedelta(days=REVIEW_RETENTION_DAYS)
        removed = 0
        for review_id, review in list(reviews.items()):
            if review.get("status") not in {"approved", "rejected"}:
                continue
            raw_time = str(review.get("decision_at") or "")
            try:
                decision_at = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
                if decision_at.tzinfo is None:
                    decision_at = decision_at.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if decision_at < cutoff:
                del reviews[review_id]
                removed += 1
        return removed

    def list_records(self, base_token: str, table_id: str) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        offset = 0
        for _page in range(100):
            payload = self.runner.run([
                "base", "+record-list", "--as", "user",
                "--base-token", base_token, "--table-id", table_id,
                "--offset", str(offset), "--limit", str(PAGE_SIZE), "--json",
            ])
            page = extract_items(payload)
            records.extend(page)
            if len(page) < PAGE_SIZE:
                return records
            offset += len(page)
        raise SyncFailure("Base record pagination exceeded 100 pages")

    def scan(self) -> dict[str, Any]:
        self.authenticate()
        base, table = self.enterprise_table
        existing = self.list_records(base["base_token"], table["table_id"])
        reviews = self.review_store()
        pruned_reviews = self.prune_reviews()
        by_node: dict[str, dict[str, Any]] = {}
        by_link: dict[str, dict[str, Any]] = {}
        for record in existing:
            fields = record_fields(record)
            if fields.get("文档节点"):
                by_node[str(fields["文档节点"])] = record
            if fields.get("飞书文档链接"):
                by_link[str(fields["飞书文档链接"])] = record

        actions: list[dict[str, Any]] = []
        seen_nodes: set[str] = set()
        for node in self.wiki_documents():
            latest = self.fetch_snapshot(node)
            seen_nodes.add(latest.node_token)
            link_value = f"[{latest.title}]({latest.url})"
            record = by_node.get(latest.node_token) or by_link.get(link_value)
            fields = record_fields(record) if record else {}
            record_id = first_scalar(record or {}, ("record_id", "id"))
            approved_revision = str(fields.get("文档版本") or "")
            approved_hash = str(fields.get("内容指纹") or "")
            for prior_review in reviews.values():
                if (
                    prior_review.get("status") == "pending"
                    and prior_review.get("node_token") == latest.node_token
                ):
                    prior_review["baseline_record_id"] = record_id or None
                    prior_review["baseline_revision_id"] = approved_revision
                    prior_review["baseline_content_hash"] = approved_hash
                    prior_review["baseline_knowledge_type"] = str(fields.get("知识类型") or "")
                    prior_review["existing_knowledge_type"] = str(fields.get("知识类型") or "")
                    prior_review["existing_status"] = fields.get("状态") or "待补充"
                    prior_review["baseline_refreshed_at"] = boot.utc_now()
            revision_ids = self.history_revision_ids(latest.obj_token)
            if latest.revision_id not in revision_ids:
                revision_ids.append(latest.revision_id)
            snapshots: list[DocumentSnapshot] = []
            for revision_id in revision_ids:
                if approved_revision and revision_is_older(revision_id, approved_revision):
                    continue
                snapshot = latest if revision_id == latest.revision_id else self.fetch_snapshot(node, revision_id)
                snapshots.append(snapshot)

            found_change = False
            for snapshot in snapshots:
                if (
                    snapshot.revision_id == approved_revision
                    and snapshot.content_hash == approved_hash
                ):
                    continue
                review_id = self.review_id(snapshot)
                prior = reviews.get(review_id)
                if prior:
                    actions.append({
                        "action": "already_" + str(prior.get("status") or "pending"),
                        "review_id": review_id,
                        "snapshot": snapshot,
                    })
                    found_change = True
                    continue
                if snapshot.blocked_reason:
                    actions.append({
                        "action": "blocked_sensitive",
                        "review_id": review_id,
                        "snapshot": snapshot,
                    })
                    found_change = True
                    continue
                if len(reviews) >= MAX_REVIEW_ITEMS:
                    raise SyncFailure(
                        f"review queue reached {MAX_REVIEW_ITEMS} items; archive decided reviews before scanning"
                    )
                reviews[review_id] = {
                    "review_id": review_id,
                    "status": "pending",
                    "node_token": snapshot.node_token,
                    "obj_token": snapshot.obj_token,
                    "revision_id": snapshot.revision_id,
                    "content_hash": snapshot.content_hash,
                    "title": snapshot.title,
                    "category": snapshot.category,
                    "summary": snapshot.summary,
                    "keywords": snapshot.keywords,
                    "url": snapshot.url,
                    "modified_by": snapshot.modified_by,
                    "detected_at": boot.utc_now(),
                    "baseline_record_id": record_id or None,
                    "baseline_revision_id": approved_revision,
                    "baseline_content_hash": approved_hash,
                    "baseline_knowledge_type": str(fields.get("知识类型") or ""),
                    "existing_knowledge_type": str(fields.get("知识类型") or ""),
                    "existing_status": fields.get("状态") or "待补充",
                }
                actions.append({
                    "action": "pending_create" if not record else "pending_update",
                    "review_id": review_id,
                    "snapshot": snapshot,
                })
                found_change = True
            if not found_change:
                actions.append({"action": "unchanged", "snapshot": latest})

        for node_token, record in by_node.items():
            if node_token not in seen_nodes:
                actions.append({
                    "action": "missing_source",
                    "record_id": first_scalar(record, ("record_id", "id")) or None,
                    "node_token": node_token,
                })

        sync_state = self.state.setdefault("enterprise_sync", {})
        sync_state["last_scan_at"] = boot.utc_now()
        action_names = {
            "pending_create", "pending_update", "already_pending", "already_approved",
            "already_rejected", "unchanged", "blocked_sensitive", "missing_source",
        }
        sync_state["last_result"] = {
            key: sum(item["action"] == key for item in actions) for key in sorted(action_names)
        }
        sync_state["last_result"]["pending_total"] = sum(
            review.get("status") == "pending" for review in reviews.values()
        )
        sync_state["last_result"]["pruned_reviews"] = pruned_reviews
        boot.atomic_write(self.config_path, self.state)
        return {"actions": actions, "counts": sync_state["last_result"]}

    def field_names(self, base_token: str, table_id: str) -> set[str]:
        payload = self.runner.run([
            "base", "+field-list", "--as", "user",
            "--base-token", base_token, "--table-id", table_id,
            "--limit", "200", "--json",
        ])
        return {
            str(item.get("name") or item.get("field_name"))
            for item in extract_items(payload)
            if item.get("name") or item.get("field_name")
        }

    def require_fields(self) -> None:
        index_base, index_table = self.enterprise_table
        ledger_base, ledger_table = self.ledger_table
        index_missing = REQUIRED_INDEX_FIELDS.difference(
            self.field_names(index_base["base_token"], index_table["table_id"])
        )
        ledger_missing = REQUIRED_LEDGER_FIELDS.difference(
            self.field_names(ledger_base["base_token"], ledger_table["table_id"])
        )
        if index_missing or ledger_missing:
            raise SyncFailure(
                "missing sync fields: index=" + ",".join(sorted(index_missing))
                + "; ledger=" + ",".join(sorted(ledger_missing))
            )

    def upsert_record(
        self,
        base_token: str,
        table_id: str,
        fields: dict[str, Any],
        record_id: str | None = None,
    ) -> dict[str, Any]:
        argv = [
            "base", "+record-upsert", "--as", "user",
            "--base-token", base_token, "--table-id", table_id,
        ]
        if record_id:
            argv.extend(["--record-id", record_id])
        argv.extend(["--json", json.dumps(fields, ensure_ascii=False, separators=(",", ":"))])
        return self.runner.run(argv)

    def find_record_by_field(
        self,
        base_token: str,
        table_id: str,
        field: str,
        value: str,
    ) -> dict[str, Any] | None:
        filter_json = json.dumps(
            {"logic": "and", "conditions": [[field, "==", value]]},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        payload = self.runner.run([
            "base", "+record-list", "--as", "user",
            "--base-token", base_token, "--table-id", table_id,
            "--filter-json", filter_json, "--limit", "200", "--json",
        ])
        matches = [item for item in extract_items(payload) if record_fields(item).get(field) == value]
        if len(matches) > 1:
            raise SyncFailure(f"multiple records match {field}={value}")
        return matches[0] if matches else None

    def matching_review(
        self,
        node_token: str,
        revision_id: str,
        content_hash: str,
    ) -> dict[str, Any]:
        matches = [
            review for review in self.review_store().values()
            if review.get("node_token") == node_token
            and str(review.get("revision_id")) == revision_id
            and review.get("content_hash") == content_hash
        ]
        if len(matches) != 1:
            raise SyncFailure("exactly one matching review is required")
        return matches[0]

    def record_for_review(self, review: dict[str, Any]) -> dict[str, Any] | None:
        index_base, index_table = self.enterprise_table
        records = self.list_records(index_base["base_token"], index_table["table_id"])
        by_node = [
            record for record in records
            if str(record_fields(record).get("文档节点") or "") == review["node_token"]
        ]
        if len(by_node) > 1:
            raise SyncFailure(f"multiple index records match node {review['node_token']}")
        if by_node:
            return by_node[0]
        baseline_id = str(review.get("baseline_record_id") or "")
        by_id = [
            record for record in records
            if first_scalar(record, ("record_id", "id")) == baseline_id
        ]
        if len(by_id) > 1:
            raise SyncFailure(f"multiple index records match record {baseline_id}")
        return by_id[0] if by_id else None

    @staticmethod
    def record_guard(record: dict[str, Any] | None) -> tuple[str, str, str, str]:
        fields = record_fields(record) if record else {}
        return (
            first_scalar(record or {}, ("record_id", "id")),
            str(fields.get("文档版本") or ""),
            str(fields.get("内容指纹") or ""),
            str(fields.get("知识类型") or ""),
        )

    def expected_guard(self, review: dict[str, Any]) -> tuple[str, str, str, str]:
        return (
            str(review.get("baseline_record_id") or ""),
            str(review.get("baseline_revision_id") or ""),
            str(review.get("baseline_content_hash") or ""),
            str(review.get("baseline_knowledge_type") or ""),
        )

    def list_reviews(self, status: str | None = "pending") -> dict[str, Any]:
        reviews = list(self.review_store().values())
        if status and status != "all":
            reviews = [review for review in reviews if review.get("status") == status]
        reviews.sort(key=lambda item: (str(item.get("detected_at") or ""), item["review_id"]))
        return {"reviews": reviews, "count": len(reviews)}

    def complete_local_approval(
        self,
        review: dict[str, Any],
        node_token: str,
        revision_id: str,
        content_hash: str,
        knowledge_type: str,
        operation_id: str,
        index_id: str,
        result: str = "approved",
    ) -> dict[str, Any]:
        review["status"] = "approved"
        review["decision_at"] = boot.utc_now()
        review["operation_id"] = operation_id
        review["index_record_id"] = index_id
        review["approved_knowledge_type"] = knowledge_type
        for candidate in self.review_store().values():
            if candidate.get("status") == "pending" and candidate.get("node_token") == node_token:
                candidate["baseline_record_id"] = index_id
                candidate["baseline_revision_id"] = revision_id
                candidate["baseline_content_hash"] = content_hash
                candidate["baseline_knowledge_type"] = knowledge_type
                candidate["existing_knowledge_type"] = knowledge_type
        sync_state = self.state.setdefault("enterprise_sync", {})
        sync_state["last_approval_at"] = boot.utc_now()
        boot.atomic_write(self.config_path, self.state)
        return {
            "result": result,
            "review_id": review["review_id"],
            "node_token": node_token,
            "revision_id": revision_id,
            "content_hash": content_hash,
            "knowledge_type": knowledge_type,
            "index_record_id": index_id,
        }

    def approve(
        self,
        node_token: str,
        revision_id: str,
        content_hash: str,
        knowledge_type: str | None = None,
    ) -> dict[str, Any]:
        self.authenticate()
        self.require_fields()
        review = self.matching_review(node_token, revision_id, content_hash)
        if review.get("status") != "pending":
            raise SyncFailure(f"review is not pending: {review.get('status')}")
        node = {
            "node_token": review["node_token"],
            "obj_token": review["obj_token"],
            "title": review["title"],
            "category": review["category"],
        }
        snapshot = self.fetch_snapshot(node, revision_id)
        if snapshot.content_hash != content_hash:
            raise SyncFailure("historical revision content no longer matches the approved fingerprint")
        if snapshot.blocked_reason:
            raise SyncFailure("approved revision contains credential-like content")

        requested_type = str(knowledge_type or "").strip()
        selected_type = requested_type or str(review.get("existing_knowledge_type") or "").strip()
        if selected_type not in self.knowledge_types:
            choices = ", ".join(sorted(self.knowledge_types))
            raise SyncFailure(
                "a valid knowledge type is required for approval; use --knowledge-type with one of: "
                + choices
            )

        index_base, index_table = self.enterprise_table
        ledger_base, ledger_table = self.ledger_table
        ledger_records = self.list_records(ledger_base["base_token"], ledger_table["table_id"])
        ledger_by_key = {
            str(record_fields(record).get("幂等键")): record
            for record in ledger_records if record_fields(record).get("幂等键")
        }
        key = (
            f"employee-approve:{snapshot.node_token}:{snapshot.revision_id}:"
            f"{snapshot.content_hash}:{selected_type}"
        )
        existing_ledger = ledger_by_key.get(key)
        ledger_fields = record_fields(existing_ledger) if existing_ledger else {}
        if ledger_fields.get("阶段") == "已完成":
            completed_record = self.record_for_review(review)
            completed_fields = record_fields(completed_record) if completed_record else {}
            completed_operation_id = str(ledger_fields.get("操作编号") or "")
            if (
                str(completed_fields.get("文档版本") or "") != revision_id
                or str(completed_fields.get("内容指纹") or "") != content_hash
                or str(completed_fields.get("知识类型") or "") != selected_type
                or not completed_operation_id
                or str(completed_fields.get("操作编号") or "") != completed_operation_id
            ):
                raise SyncFailure("completed approval ledger does not match the canonical index")
            completed_index_id = first_scalar(completed_record or {}, ("record_id", "id"))
            return self.complete_local_approval(
                review, node_token, revision_id, content_hash, selected_type,
                completed_operation_id, completed_index_id, "reconciled",
            )

        initial_record = self.record_for_review(review)
        if self.record_guard(initial_record) != self.expected_guard(review):
            raise SyncFailure("enterprise index changed after detection; rescan before approval")

        ledger_id = first_scalar(existing_ledger or {}, ("record_id", "id")) or None
        operation_id = str(ledger_fields.get("操作编号") or new_operation_id())
        if not ledger_id:
            created_ledger = self.upsert_record(
                ledger_base["base_token"], ledger_table["table_id"],
                {
                    "操作编号": operation_id,
                    "幂等键": key,
                    "操作类型": "员工编辑同步",
                    "目标范围": "企业",
                    "阶段": "准备",
                    "文档标识": snapshot.node_token,
                    "请求摘要": f"批准企业文档版本：{snapshot.title} revision={snapshot.revision_id}",
                    "重试次数": 0,
                    "开始时间": lark_time(self.state),
                },
            )
            ledger_id = first_scalar(created_ledger, ("record_id", "id"))
            if not ledger_id:
                found = self.find_record_by_field(
                    ledger_base["base_token"], ledger_table["table_id"], "幂等键", key
                )
                ledger_id = first_scalar(found or {}, ("record_id", "id"))
            if not ledger_id:
                raise SyncFailure("ledger create succeeded without a recoverable record_id")

        try:
            current_record = self.record_for_review(review)
            if self.record_guard(current_record) != self.record_guard(initial_record):
                raise SyncFailure("enterprise index changed during approval; stale write blocked")
            current_id = first_scalar(current_record or {}, ("record_id", "id")) or None
            now = lark_time(self.state)
            index_payload = {
                "知识标题": snapshot.title,
                "企业分类": snapshot.category,
                "知识类型": selected_type,
                "摘要": snapshot.summary,
                "关键词": snapshot.keywords,
                "飞书文档链接": f"[{snapshot.title}]({snapshot.url})",
                "状态": review.get("existing_status") or "待补充",
                "文档节点": snapshot.node_token,
                "文档版本": snapshot.revision_id,
                "内容指纹": snapshot.content_hash,
                "同步状态": "已同步",
                "最近同步时间": now,
                "最近修改人": snapshot.modified_by,
                "信息来源": "飞书员工直接编辑（管理员批准版本）",
                "操作编号": operation_id,
                "来源类型": "飞书员工编辑",
                "链接状态": "正常",
                "最近核验时间": now,
            }
            updated = self.upsert_record(
                index_base["base_token"], index_table["table_id"], index_payload, current_id,
            )
            index_id = current_id or first_scalar(updated, ("record_id", "id"))
            verified = self.find_record_by_field(
                index_base["base_token"], index_table["table_id"],
                "文档节点", snapshot.node_token,
            )
            verified_fields = record_fields(verified) if verified else {}
            if (
                str(verified_fields.get("文档版本") or "") != snapshot.revision_id
                or str(verified_fields.get("内容指纹") or "") != snapshot.content_hash
                or str(verified_fields.get("知识类型") or "") != selected_type
                or str(verified_fields.get("操作编号") or "") != operation_id
            ):
                raise SyncFailure("index read-back did not match the approved revision and operation")
            index_id = index_id or first_scalar(verified, ("record_id", "id"))
            self.upsert_record(
                ledger_base["base_token"], ledger_table["table_id"],
                {
                    "阶段": "已完成",
                    "索引记录ID": index_id,
                    "完成时间": lark_time(self.state),
                    "错误说明": None,
                },
                ledger_id,
            )
        except Exception as exc:
            self.upsert_record(
                ledger_base["base_token"], ledger_table["table_id"],
                {"阶段": "待修复", "错误说明": str(exc)[:500]}, ledger_id,
            )
            raise

        return self.complete_local_approval(
            review, node_token, revision_id, content_hash, selected_type, operation_id, index_id
        )

    def reject(
        self,
        node_token: str,
        revision_id: str,
        content_hash: str,
        reason: str = "",
    ) -> dict[str, Any]:
        self.authenticate()
        review = self.matching_review(node_token, revision_id, content_hash)
        if review.get("status") != "pending":
            raise SyncFailure(f"review is not pending: {review.get('status')}")
        review["status"] = "rejected"
        review["decision_at"] = boot.utc_now()
        review["decision_reason"] = reason[:500]
        boot.atomic_write(self.config_path, self.state)
        return {
            "result": "rejected",
            "review_id": review["review_id"],
            "node_token": node_token,
            "revision_id": revision_id,
            "content_hash": content_hash,
        }

    def apply(self) -> dict[str, Any]:
        raise SyncFailure(
            "legacy apply is disabled because it could publish an unreviewed latest revision; "
            "run scan, then approve an exact node/revision/fingerprint"
        )


def public_result(result: dict[str, Any]) -> dict[str, Any]:
    if "actions" in result:
        return {
            "counts": result["counts"],
            "actions": [
                {
                    "action": item["action"],
                    "title": item.get("snapshot").title if item.get("snapshot") else None,
                    "category": item.get("snapshot").category if item.get("snapshot") else None,
                    "review_id": item.get("review_id"),
                    "node_token": (
                        item.get("snapshot").node_token if item.get("snapshot")
                        else item.get("node_token")
                    ),
                    "revision_id": (
                        item.get("snapshot").revision_id if item.get("snapshot") else None
                    ),
                    "content_hash": (
                        item.get("snapshot").content_hash if item.get("snapshot") else None
                    ),
                }
                for item in result["actions"]
            ],
        }
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("scan", "list", "approve", "reject", "apply"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, default=boot.default_config_path())
        command.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
        command.add_argument("--lark-cli")
        command.add_argument("--max-nodes", type=int, default=MAX_WIKI_NODES)
        command.add_argument("--json", action="store_true", dest="as_json")
        if name == "apply":
            command.add_argument("--confirm-sync", action="store_true")
        if name == "list":
            command.add_argument(
                "--status", choices=("pending", "approved", "rejected", "all"),
                default="pending",
            )
        if name in {"approve", "reject"}:
            command.add_argument("--node-token", required=True)
            command.add_argument("--revision-id", required=True)
            command.add_argument("--content-hash", required=True)
        if name == "approve":
            command.add_argument("--confirm-approve", action="store_true")
            command.add_argument("--knowledge-type")
        if name == "reject":
            command.add_argument("--confirm-reject", action="store_true")
            command.add_argument("--reason", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "apply":
            raise SyncFailure(
                "legacy apply is disabled; scan first and approve an exact revision"
            )
        if args.command == "approve" and not args.confirm_approve:
            raise SyncFailure("approve requires --confirm-approve because it writes Base records")
        if args.command == "reject" and not args.confirm_reject:
            raise SyncFailure("reject requires --confirm-reject")
        with instance_lock(args.config):
            manifest = boot.load_json(args.manifest)
            state = boot.load_json(args.config)
            boot.ensure_manifest_state(state, manifest)
            if state.get("status") != "ready":
                raise SyncFailure("private instance must be ready before enterprise synchronization")
            runner = boot.SubprocessRunner(args.lark_cli)
            sync = EnterpriseSynchronizer(manifest, state, args.config, runner, args.max_nodes)
            if args.command == "scan":
                result = sync.scan()
            elif args.command == "list":
                result = sync.list_reviews(args.status)
            elif args.command == "approve":
                result = sync.approve(
                    args.node_token, args.revision_id, args.content_hash, args.knowledge_type
                )
            else:
                result = sync.reject(
                    args.node_token, args.revision_id, args.content_hash, args.reason
                )
        print(json.dumps(public_result(result), ensure_ascii=False, indent=2))
        return 0
    except (boot.BootstrapFailure, SyncFailure) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
