#!/usr/bin/env python3
"""Run the complete local-only Phase A audit and emit machine-readable evidence."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def command(name: str, argv: list[str], cwd: Path) -> dict[str, object]:
    child_env = dict(os.environ)
    child_env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    completed = subprocess.run(
        argv,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        env=child_env,
    )
    return {
        "name": name,
        "status": "pass" if completed.returncode == 0 else "fail",
        "exit_code": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }


def parse_local_data(project_root: Path) -> dict[str, object]:
    failures: list[str] = []
    files = sorted(path for path in project_root.rglob("*.json") if ".git" not in path.parts)
    for path in files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            failures.append(f"{path.relative_to(project_root)}: {exc}")
    return {
        "name": "local_json_parse",
        "status": "pass" if not failures else "fail",
        "files_checked": len(files),
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, help="optional JSON evidence path")
    args = parser.parse_args()

    skill_root = Path(__file__).resolve().parents[1]
    project_root = skill_root.parent
    results = [
        command(
            "skill_contract",
            [sys.executable, str(skill_root / "scripts" / "validate_skill_contract.py"), str(skill_root)],
            project_root,
        ),
        command(
            "unit_tests",
            [sys.executable, "-m", "unittest", "discover", "-s", str(skill_root / "tests"), "-v"],
            project_root,
        ),
        parse_local_data(project_root),
    ]
    acceptance_evidence = command(
        "acceptance_evidence",
        [
            sys.executable,
            str(skill_root / "scripts" / "validate_acceptance_evidence.py"),
            str(project_root),
        ],
        project_root,
    )
    status = "pass" if all(item["status"] == "pass" for item in results) else "fail"
    payload = {
        "audit": "Phase A local static contract audit",
        "status": status,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "local files only; no Feishu API call or external mutation",
        "results": results,
        "external_evidence": {
            "status": "current" if acceptance_evidence["status"] == "pass" else "stale",
            "reason": (
                "Schema read-back and sandbox tests require explicit authorization and user identity."
                if acceptance_evidence["status"] == "pass"
                else "Live acceptance evidence is missing or stale; new user-authorized evidence is required."
            ),
            "acceptance_evidence": acceptance_evidence,
        },
    }
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
