#!/usr/bin/env python3
"""Validate consistency of local sandbox acceptance evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


CASE_RE = re.compile(r"^\| ((?:T(?:02S|\d{2})|B\d{2}|S\d{2})) \|", re.MULTILINE)
PLAN_DIGEST_RE = re.compile(r"^Acceptance plan SHA-256:\s*`?([a-f0-9]{64})`?\s*$", re.MULTILINE)
DOC_ID_RE = re.compile(r"^[A-Za-z0-9]{20,40}$")
RECORD_ID_RE = re.compile(r"^recv[A-Za-z0-9]{8,}$")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_root", type=Path)
    args = parser.parse_args()

    root = args.project_root.resolve()
    skill_root = Path(__file__).resolve().parents[1]
    plan_path = skill_root / "references" / "acceptance-test-plan.md"
    report_path = root / "quality" / "sandbox-test-report-2026-08-06.md"
    manifest_path = root / "quality" / "sandbox-test-manifest-2026-08-06.json"
    missing = [path for path in (report_path, manifest_path) if not path.is_file()]
    if missing:
        print("FAIL\tacceptance evidence files are missing; run an authorized sandbox acceptance")
        print("SUMMARY\tfail\t{}")
        return 1
    plan = plan_path.read_text(encoding="utf-8")
    report = report_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    planned = set(CASE_RE.findall(plan))
    reported = set(CASE_RE.findall(report))
    verified_list = manifest.get("verified_cases", [])
    verified = set(verified_list)
    errors: list[str] = []
    plan_digest = hashlib.sha256(plan.encode("utf-8")).hexdigest()
    report_digest_match = PLAN_DIGEST_RE.search(report)
    report_digest = report_digest_match.group(1) if report_digest_match else ""

    if manifest.get("acceptance_plan_sha256") != plan_digest:
        errors.append("manifest acceptance_plan_sha256 is missing or stale")
    if report_digest != plan_digest:
        errors.append("report acceptance plan digest is missing or stale")

    if len(verified_list) != len(verified):
        errors.append("verified_cases contains duplicates")
    if verified - planned:
        errors.append(f"verified cases missing from plan: {sorted(verified - planned)}")
    if verified != reported:
        errors.append(
            f"manifest/report case mismatch: manifest_only={sorted(verified - reported)}, "
            f"report_only={sorted(reported - verified)}"
        )
    if manifest.get("canonical_resources_mutated") is not False:
        errors.append("canonical_resources_mutated must remain false")

    resources = manifest.get("resources", {})
    documents = resources.get("documents", [])
    records = resources.get("records", [])
    doc_ids = [item.get("document_id", "") for item in documents]
    record_ids = [item.get("record_id", "") for item in records]
    if len(doc_ids) != len(set(doc_ids)):
        errors.append("duplicate document ID in manifest")
    if len(record_ids) != len(set(record_ids)):
        errors.append("duplicate record ID in manifest")
    if any(not DOC_ID_RE.fullmatch(value) for value in doc_ids):
        errors.append("invalid document ID format")
    if any(not RECORD_ID_RE.fullmatch(value) for value in record_ids):
        errors.append("invalid record ID format")
    pending_cleanup = resources.get("unintended_empty_bases", [])
    completed_cleanup = resources.get("cleaned_up_bases", [])
    if not pending_cleanup and not completed_cleanup:
        errors.append("unintended empty bases must remain tracked before or after cleanup")
    if completed_cleanup and any(item.get("status") != "deleted_to_recycle_bin" for item in completed_cleanup):
        errors.append("cleaned_up_bases contains an unverified cleanup status")

    checks = {
        "planned_cases": len(planned),
        "verified_cases": len(verified),
        "documents": len(documents),
        "records": len(records),
        "canonical_resources_mutated": manifest.get("canonical_resources_mutated"),
        "acceptance_plan_sha256": plan_digest,
    }
    if errors:
        for error in errors:
            print(f"FAIL\t{error}")
        print(f"SUMMARY\tfail\t{json.dumps(checks, ensure_ascii=False)}")
        return 1

    print(f"PASS\tmanifest_report_alignment\tcases={len(verified)}")
    print(f"PASS\tresource_ids\tdocuments={len(documents)}, records={len(records)}")
    print("PASS\tcanonical_isolation\tcanonical_resources_mutated=false")
    print(f"SUMMARY\tpass\t{json.dumps(checks, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
