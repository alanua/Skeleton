#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from core.exact_source_intake import SourceIntakeError, verify_exact_source_intake


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify an operator-staged exact private source snapshot")
    parser.add_argument("private_root", type=Path)
    args = parser.parse_args()
    try:
        result = verify_exact_source_intake(args.private_root)
    except SourceIntakeError as exc:
        print(json.dumps({"status": "blocked", "reason": exc.reason_code}, sort_keys=True))
        return 2
    print(json.dumps(result.public_receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
