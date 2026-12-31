"""scripts/audit_python.py: a hole with a fix fails the check; one without is only shown."""

from __future__ import annotations

import importlib.util

from tests.test_docs_links import ROOT

spec = importlib.util.spec_from_file_location("audit_python", ROOT / "scripts/audit_python.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def test_only_a_hole_with_a_fixed_version_counts_as_fixable():
    report = {
        "dependencies": [
            {"name": "clean", "version": "1.0", "vulns": []},
            {"name": "old", "version": "1.0", "vulns": [{"id": "A-1", "fix_versions": ["1.1"]}]},
            {"name": "stuck", "version": "2.0", "vulns": [{"id": "B-2", "fix_versions": []}]},
        ]
    }
    assert audit.fixable(report) == (
        ["old 1.0: A-1, fixed in 1.1"],
        ["stuck 2.0: B-2, no fixed version yet"],
    )
