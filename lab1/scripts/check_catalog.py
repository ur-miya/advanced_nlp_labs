# Check workspace/catalog.json against the disk.
# Usage: python -m lab1.scripts.check_catalog [workspace_dir]

from __future__ import annotations

import json
import sys
from pathlib import Path

from shared.catalog import validate_catalog

LAB_DIR = Path(__file__).resolve().parents[1]


def main() -> int:
    workspace = Path(sys.argv[1]) if len(sys.argv) > 1 else LAB_DIR / "workspace"
    issues = validate_catalog(workspace)
    print(json.dumps(issues, indent=2, ensure_ascii=False))
    return 1 if any(i["severity"] == "error" for i in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
