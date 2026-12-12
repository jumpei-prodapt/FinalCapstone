"""Structural rules for app/. Failure messages say how to fix the code.

These support the leak requirements but do not prove them, so they carry no req marker:
the security gate needs the dynamic leak tests in tests/leakage.
"""

from pathlib import Path

from harness.arch import forbidden_llm_imports, unsafe_log_calls

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
GATEWAY = APP / "llm" / "gateway.py"


def test_app_package_exists() -> None:
    assert (APP / "__init__.py").is_file(), "app/ must be a package; the checks below scan it"


def test_only_the_gateway_talks_to_an_llm_sdk() -> None:
    found = forbidden_llm_imports(APP, GATEWAY)
    assert not found, (
        "LLM SDK imported outside app/llm/gateway.py:\n  "
        + "\n  ".join(map(str, found))
        + "\nFix: call the gateway (app.llm.gateway). It checks every prompt and response "
        "for clear sensitive values and fails closed. No other module may reach the LLM."
    )


def test_logs_carry_no_free_form_data() -> None:
    found = unsafe_log_calls(APP)
    assert not found, (
        "Logger calls that can put data into logs:\n  "
        + "\n  ".join(map(str, found))
        + "\nFix: use app.observability.log_event('<constant.event.name>', field=value). "
        "It keeps only allow-listed fields (ids, stage, outcome, timing, cost). Do not log "
        "request bodies, exception text or tracebacks."
    )
