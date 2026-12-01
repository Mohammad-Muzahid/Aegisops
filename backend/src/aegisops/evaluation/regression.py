"""Regression gate: compares an evaluation summary with the committed baseline.

A metric may not get worse than the baseline by more than its tolerance. Used by `make evaluate` and CI.
"""

import json
from pathlib import Path
from typing import Any

HIGHER_IS_BETTER = ["root_cause_accuracy", "evidence_accuracy", "tool_selection_accuracy", "classification_accuracy",
                    "task_completion", "remediation_success", "execution_safety"]  # fmt: skip
LOWER_IS_BETTER = ["false_positive_rate", "false_negative_rate"]


def compare(summary: dict[str, Any], baseline_file: Path, tolerance: float = 0.0) -> list[str]:
    if not baseline_file.exists():
        return []
    base = json.loads(baseline_file.read_text())["summary"]
    problems = []
    for key in HIGHER_IS_BETTER:
        if base.get(key) is not None and summary.get(key) is not None and summary[key] < base[key] - tolerance:
            problems.append(f"{key} fell from {base[key]} to {summary[key]}")
    for key in LOWER_IS_BETTER:
        if base.get(key) is not None and summary.get(key) is not None and summary[key] > base[key] + tolerance:
            problems.append(f"{key} rose from {base[key]} to {summary[key]}")
    return problems
