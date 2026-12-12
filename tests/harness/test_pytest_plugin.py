"""The pytest rules must fail runs with skipped tests and gates with missing requirements."""

import pytest

from harness.pytest_plugin import load_required

PLUGIN = ("-p", "harness.pytest_plugin")


def test_a_skipped_test_fails_the_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.skip(reason="not now")
        def test_skipped():
            pass

        def test_ok():
            pass
        """
    )
    assert pytester.runpytest(*PLUGIN).ret == pytest.ExitCode.TESTS_FAILED


def test_an_xfailed_test_fails_the_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.xfail(reason="known")
        def test_x():
            assert False
        """
    )
    assert pytester.runpytest(*PLUGIN).ret == pytest.ExitCode.TESTS_FAILED


def test_all_passing_run_still_passes(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_ok():\n    pass\n")
    assert pytester.runpytest(*PLUGIN).ret == pytest.ExitCode.OK


def test_gate_with_missing_requirements_fails(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_unmarked():\n    pass\n")
    result = pytester.runpytest(*PLUGIN, "--require-gate=ai")
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(
        ["*Required tests are missing, so the gate fails*", "*NO-REJECT-ENUM*"]
    )


def test_an_incomplete_gate_still_runs_its_tests(pytester: pytest.Pytester) -> None:
    """CI must show whether the tests that exist pass, even before the gate is complete."""
    pytester.makepyfile(
        """
        import pytest

        @pytest.mark.req("NO-REJECT-ENUM")
        def test_marked():
            pass

        def test_other():
            pass
        """
    )
    result = pytester.runpytest(*PLUGIN, "--require-gate=ai")
    result.assert_outcomes(passed=2)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*NO-REJECT-DB-SCHEMA*"])
    result.stdout.no_fnmatch_line("*  ai: *NO-REJECT-ENUM*")


def test_a_failing_test_in_an_incomplete_gate_is_reported(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_broken():\n    assert False\n")
    result = pytester.runpytest(*PLUGIN, "--require-gate=ai")
    result.assert_outcomes(failed=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*Required tests are missing*"])


def test_an_incomplete_gate_with_no_tests_still_fails(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("x = 1\n")
    result = pytester.runpytest(*PLUGIN, "--require-gate=ai")
    assert result.ret != pytest.ExitCode.OK


def test_gate_with_every_requirement_marked_passes(pytester: pytest.Pytester) -> None:
    ids = sorted(load_required()["ai"])
    body = "import pytest\n" + "".join(
        f'\n@pytest.mark.req("{rid}")\ndef test_{i}():\n    pass\n' for i, rid in enumerate(ids)
    )
    pytester.makepyfile(body)
    assert pytester.runpytest(*PLUGIN, "--require-gate=ai").ret == pytest.ExitCode.OK


def test_unknown_gate_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_ok():\n    pass\n")
    result = pytester.runpytest(*PLUGIN, "--require-gate=nope")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
