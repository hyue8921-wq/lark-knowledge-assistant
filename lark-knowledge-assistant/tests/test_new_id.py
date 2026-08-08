from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "new_id.py"
SPEC = importlib.util.spec_from_file_location("new_id", SCRIPT)
assert SPEC and SPEC.loader
NEW_ID = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NEW_ID)


class NewIdTests(unittest.TestCase):
    def test_crockford_boundaries(self) -> None:
        self.assertEqual(NEW_ID.encode_crockford(0, 2), "00")
        self.assertEqual(NEW_ID.encode_crockford(31, 1), "Z")
        with self.assertRaises(ValueError):
            NEW_ID.encode_crockford(32, 1)

    def test_prefixed_ulid_format_and_uniqueness(self) -> None:
        all_values: list[str] = []
        for prefix in NEW_ID.PREFIXES.values():
            values = [f"{prefix}-{NEW_ID.new_ulid()}" for _ in range(10_000)]
            self.assertEqual(len(values), len(set(values)))
            self.assertTrue(
                all(re.fullmatch(rf"{prefix}-[0-9A-HJKMNP-TV-Z]{{26}}", value) for value in values)
            )
            all_values.extend(values)
        self.assertEqual(len(all_values), 30_000)
        self.assertEqual(len(all_values), len(set(all_values)))

    def test_declared_prefixes(self) -> None:
        self.assertEqual(NEW_ID.PREFIXES, {"event": "EVT", "operation": "OP", "batch": "BATCH"})


if __name__ == "__main__":
    unittest.main()
