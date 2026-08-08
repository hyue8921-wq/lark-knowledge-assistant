#!/usr/bin/env python3
"""Generate collision-resistant, time-sortable IDs without external packages."""

from __future__ import annotations

import argparse
import secrets
import time


ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
PREFIXES = {"event": "EVT", "operation": "OP", "batch": "BATCH"}


def encode_crockford(value: int, length: int) -> str:
    chars = ["0"] * length
    for index in range(length - 1, -1, -1):
        chars[index] = ALPHABET[value & 31]
        value >>= 5
    if value:
        raise ValueError("value does not fit requested length")
    return "".join(chars)


def new_ulid() -> str:
    timestamp_ms = int(time.time() * 1000)
    if timestamp_ms >= 1 << 48:
        raise OverflowError("timestamp exceeds ULID range")
    return encode_crockford(timestamp_ms, 10) + encode_crockford(secrets.randbits(80), 16)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", choices=sorted(PREFIXES), required=True)
    parser.add_argument("--count", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.count <= 10000:
        parser.error("--count must be between 1 and 10000")
    prefix = PREFIXES[args.kind]
    for _ in range(args.count):
        print(f"{prefix}-{new_ulid()}")


if __name__ == "__main__":
    main()
