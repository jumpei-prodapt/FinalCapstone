"""Labels and reading order for the existing AI report. Only the API rates a check."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from web.display import label

# Wording follows docs/ai-monitoring-alerts.md. No notification or control is triggered.
GUIDE = {
    "model_hold_rate": (
        "AI calls on hold",
        "AI operations",
        "Check which step is on hold and why.",
    ),
    "llm_unavailable_rate": (
        "AI connection failures",
        "AI operations",
        "Check the provider status and the account quota.",
    ),
    "llm_output_invalid_rate": (
        "Unexpected response format",
        "AI operations",
        "Compare the model and prompt with the previous release.",
    ),
    "llm_prompt_blocked_rate": (
        "Blocked requests",
        "Security",
        "Check how sensitive fields are masked before submission.",
    ),
    "llm_response_blocked_rate": (
        "Blocked responses",
        "Security",
        "Check why the privacy filter blocked a response.",
    ),
    "stage_hold_rate": (
        "Runs on hold",
        "Operations lead",
        "Review the hold reasons for this step.",
    ),
    "coverage_unclear_rate": (
        "Unclear coverage conditions",
        "Operations lead",
        "Check missing documents and policy versions.",
    ),
    "copilot_cannot_answer_rate": (
        "Unanswered questions",
        "AI operations",
        "Review the reasons for unanswered questions.",
    ),
    "cost_per_claim_inr": (
        "AI cost per claim",
        "AI operations",
        "Check token usage by step and look for retries.",
    ),
    "latency_p95_ms": (
        "Response time (P95)",
        "AI operations",
        "Check provider latency and processing load.",
    ),
    "denials": (
        "Stopped attempts",
        "Security",
        "Ask security to review repeated attempts in the audit log.",
    ),
    "unknown_tool_denials": (
        "Unregistered tool calls",
        "Security",
        "Ask security to investigate the stopped Copilot request.",
    ),
    "psi": (
        "Change in incoming claims",
        "AI operations",
        "Compare the affected segment with the reference sample.",
    ),
}
HOLD_REASONS = {
    "llm_unavailable": ("AI unavailable", GUIDE["llm_unavailable_rate"][2]),
    "llm_output_invalid": ("Unexpected response", GUIDE["llm_output_invalid_rate"][2]),
    "llm_response_blocked": ("Response blocked", GUIDE["llm_response_blocked_rate"][2]),
    "llm_prompt_blocked": ("Request blocked", GUIDE["llm_prompt_blocked_rate"][2]),
    "unknown_tool": ("Unregistered tool", GUIDE["unknown_tool_denials"][2]),
}


def _value(metric: str, raw: Any) -> str:
    if raw is None:
        return "—"
    value = Decimal(str(raw))
    if metric.endswith("_rate"):
        return f"{(value * 100).normalize():f}%"
    if metric == "latency_p95_ms":
        return f"{value / 1000:,.3f}".rstrip("0").rstrip(".") + " s"
    if metric == "cost_per_claim_inr":
        return f"₹{value:,.4f}"
    return f"{value:,f}" if value % 1 else f"{value:,.0f}"


def _check(row: dict[str, Any]) -> dict[str, str]:
    metric, _, detail = row["metric"].partition(".")
    title, owner, action = GUIDE.get(
        metric, (label(metric), "Operations lead", "Review the threshold details.")
    )
    return {
        "title": title,
        "detail": detail,
        "owner": owner,
        "action": action,
        "status": row["status"],
        "value": _value(metric, row["value"]),
        "limit": _value(metric, row.get(row["status"])),
    }


def triage(report: dict[str, Any]) -> dict[str, Any]:
    """Keep calls separate from stage runs. One run can make several calls or none."""
    checks = [_check(c) for c in report["checks"]]
    alerts = [c for status in ("red", "amber") for c in checks if c["status"] == status]
    holds: dict[tuple[str, str], dict[str, Any]] = {}
    for source in ("model_calls", "stages"):
        for row in report[source]["by_stage"]:
            for code, count in row.get("holds_by_reason", {}).items():
                reason, action = HOLD_REASONS.get(
                    code, (label(code), "Review the audit reason with operations.")
                )
                hold = holds.setdefault(
                    (row["stage"], code),
                    {"stage": row["stage"], "reason": reason, "action": action, "code": code},
                )
                hold[source] = count
    return {"alerts": alerts, "holds": list(holds.values())}
