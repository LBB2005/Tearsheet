"""Known security holes in the engine's locked packages (CI's "audits" job).

    uv run --project engine python scripts/audit_python.py

Asks pip-audit about every package in engine/uv.lock, the test tools included. It prints all it
finds, and fails when any of them has a fixed version to move to. One without a fix can't be
acted on yet, so it is printed and doesn't fail: read it, and check the engine doesn't reach it.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE = Path(__file__).parents[1] / "engine"
PIP_AUDIT = "pip-audit==2.10.1"


def fixable(report: dict) -> tuple[list[str], list[str]]:
    """The report's holes as lines: those with a fixed version, and those without."""
    with_fix, without = [], []
    for package in report["dependencies"]:
        for hole in package.get("vulns", []):
            fixes = ", ".join(hole["fix_versions"])
            line = f"{package['name']} {package['version']}: {hole['id']}"
            if fixes:
                with_fix.append(f"{line}, fixed in {fixes}")
            else:
                without.append(f"{line}, no fixed version yet")
    return with_fix, without


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        locked = Path(folder) / "requirements.txt"
        subprocess.run(
            ["uv", "export", "--locked", "--no-emit-project", "--all-groups", "-q", "-o", locked],
            cwd=ENGINE,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        run = subprocess.run(
            ["uvx", PIP_AUDIT, "-r", locked, "--disable-pip", "--require-hashes", "-f", "json"],
            capture_output=True,
            text=True,
        )
    # pip-audit exits 1 when it finds anything, and with no JSON when it couldn't look.
    try:
        report = json.loads(run.stdout)
    except json.JSONDecodeError:
        print(run.stderr, file=sys.stderr)
        return 2
    with_fix, without = fixable(report)
    skipped = [p["name"] for p in report["dependencies"] if "skip_reason" in p]
    print(f"{len(report['dependencies'])} packages checked, {len(skipped)} skipped {skipped or ''}")
    for line in without:
        print(f"waiting: {line}")
    for line in with_fix:
        print(f"FIX:     {line}")
    print(f"{len(with_fix)} with a fixed version, {len(without)} without")
    return 1 if with_fix or skipped else 0


if __name__ == "__main__":
    sys.exit(main())
