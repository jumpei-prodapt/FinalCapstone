"""The demo launcher (`make demo`, ADR-142): port choice, commands and environments, the
model key reaching the API process only and never being echoed, arguments, and stopping
the children. No port is bound here and no server is started."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from scripts.demo import launch
from scripts.demo.launch import Child, LaunchError

FAKE_KEY = "sk-fake-demo-launch-test-0000"  # a throwaway value, never a real key


# --- ports ---


def test_the_preferred_port_is_used_when_free() -> None:
    assert launch.pick_port(8000, is_free=lambda port: True) == 8000


def test_a_taken_port_moves_to_the_next_free_one() -> None:
    busy = {8000, 8001}
    assert launch.pick_port(8000, is_free=lambda port: port not in busy) == 8002


def test_the_web_ui_never_gets_the_apis_port() -> None:
    assert launch.pick_port(8000, taken=(8000,), is_free=lambda port: True) == 8001


def test_no_free_port_is_a_clear_error() -> None:
    with pytest.raises(LaunchError, match="no free port in 8700-8702"):
        launch.pick_port(8700, tries=3, is_free=lambda port: False)


# --- environments and commands ---


def test_the_web_ui_never_gets_the_key_and_is_wired_to_the_api_port(tmp_path: Path) -> None:
    shell = {
        "PATH": "/usr/bin",
        "OPENAI_API_KEY": FAKE_KEY,
        "OPENAI_ORG_ID": "org-fake",
        "UV_ENV_FILE": ".env",
    }
    env = launch.web_env(shell, "http://127.0.0.1:8003", tmp_path / "tokens.json")
    assert not any(name.startswith("OPENAI_") for name in env)
    assert "UV_ENV_FILE" not in env, "uv must not load a key file into the web UI"
    assert FAKE_KEY not in repr(env)
    assert env["WEB_API_URL"] == "http://127.0.0.1:8003"
    assert env["WEB_TOKENS_FILE"] == str(tmp_path / "tokens.json")
    assert env["PATH"] == "/usr/bin"
    command = launch.web_command(8700)
    assert command[1:3] == ["-m", "web.serve"] and command[-2:] == ["--port", "8700"]
    assert "127.0.0.1" in command


def test_the_api_keeps_a_key_from_the_shell_and_gets_a_lasting_model_folder() -> None:
    env = launch.api_env({"OPENAI_API_KEY": FAKE_KEY})
    assert env["OPENAI_API_KEY"] == FAKE_KEY
    assert env["FASTEMBED_CACHE_PATH"] == str(launch.FASTEMBED_DIR)
    assert "demo" not in Path(env["FASTEMBED_CACHE_PATH"]).parts, "the seed rewrites data/demo/"
    chosen = launch.api_env({"FASTEMBED_CACHE_PATH": "/elsewhere"})
    assert chosen["FASTEMBED_CACHE_PATH"] == "/elsewhere"


def test_the_seed_never_gets_the_key() -> None:
    assert "OPENAI_API_KEY" not in launch.withheld({"OPENAI_API_KEY": FAKE_KEY, "HOME": "/h"})


def test_the_key_file_reaches_the_api_command_only(tmp_path: Path) -> None:
    key_file = tmp_path / "owner.env"
    api = launch.api_command(8000, key_file, "/bin/uv")
    assert api[:5] == ["/bin/uv", "run", "--frozen", "--env-file", str(key_file)]
    assert api[-5:] == ["scripts.demo.serve", "--host", "127.0.0.1", "--port", "8000"]
    web = launch.web_command(8700)
    assert str(key_file) not in web and "--env-file" not in web
    assert web == [sys.executable, "-m", "web.serve", "--host", "127.0.0.1", "--port", "8700"]


def test_without_a_key_file_the_api_runs_on_this_python() -> None:
    assert launch.api_command(8010, None, None)[:3] == [sys.executable, "-m", "scripts.demo.serve"]


def test_a_key_file_without_uv_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(LaunchError, match="needs uv"):
        launch.api_command(8000, tmp_path / "owner.env", None)


def test_the_key_file_is_checked_for_existence_but_never_read(tmp_path: Path) -> None:
    key_file = tmp_path / "owner.env"
    key_file.write_text(f"OPENAI_API_KEY={FAKE_KEY}\n", encoding="utf-8")
    key_file.chmod(0o000)  # any read would fail
    try:
        assert launch.resolve_env_file(key_file) == key_file
    finally:
        key_file.chmod(0o600)
    with pytest.raises(LaunchError, match="ENV_FILE not found: missing.env"):
        launch.resolve_env_file(Path("missing.env"))


# --- the key status: "set" or "not set", never the value ---


def test_the_key_status_comes_from_the_probes_exit_code_only(tmp_path: Path) -> None:
    key_file = tmp_path / "owner.env"
    seen: list[dict[str, Any]] = []

    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        seen.append({"argv": argv, **kwargs})
        return subprocess.CompletedProcess(argv, 0)

    assert launch.key_status(key_file, {}, "/bin/uv", run=run) == "set"
    [call] = seen
    assert call["argv"][:5] == ["/bin/uv", "run", "--frozen", "--env-file", str(key_file)]
    assert call["stdout"] is subprocess.DEVNULL and call["stderr"] is subprocess.DEVNULL
    not_set = launch.key_status(
        key_file, {}, "/bin/uv", run=lambda argv, **kw: subprocess.CompletedProcess(argv, 1)
    )
    assert not_set == "not set"


@pytest.mark.parametrize(
    ("shell", "expected"), [({"OPENAI_API_KEY": FAKE_KEY}, "set"), ({}, "not set")]
)
def test_the_real_probe_reports_a_shell_key_without_printing_it(
    shell: dict[str, str], expected: str, capfd: pytest.CaptureFixture[str]
) -> None:
    environ = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"} | shell
    assert launch.key_status(None, environ, None) == expected
    out, err = capfd.readouterr()
    assert FAKE_KEY not in out + err


def test_the_summary_names_urls_key_status_tokens_and_every_scene(tmp_path: Path) -> None:
    text = launch.summary(
        "http://127.0.0.1:8702",
        "http://127.0.0.1:8001",
        "not set",
        tmp_path / "t.json",
        seeded=True,
    )
    for part in (
        "Web UI:     http://127.0.0.1:8702",
        "http://127.0.0.1:8001",
        "Model key:  not set",
    ):
        assert part in text
    assert "account menu at the top right" in text, "the web UI's identity picker"
    assert "streamlit" not in text.lower() and "sidebar" not in text.lower()
    assert str(tmp_path / "t.json") in text
    for scene in ("Q5", "Q3", "Hold", "Q6", "Q1", "Trace"):
        assert f"  {scene} " in text
    assert "no key: recorded replies" in text, "Q1 says what shows without the key"
    order = [text.index(f"  {scene} ") for scene in ("Q5", "Q3", "Hold", "Q6", "Q1", "Trace")]
    assert order == sorted(order), "the presentation's order (slide 10)"
    with_key = launch.summary("u", "a", "set", tmp_path / "t.json", seeded=False)
    assert "no key: recorded replies" not in with_key and "KEEP=1" in with_key


# --- arguments ---


def test_the_defaults_reseed_and_open_the_browser() -> None:
    args = launch.parse_args([])
    assert (args.keep, args.env_file, args.open) == (False, None, True)
    assert (args.api_port, args.web_port) == (8000, 8700)
    assert not hasattr(args, "workbench_port") and not hasattr(args, "web"), "one UI (ADR-169)"


def test_keep_env_file_and_no_open_are_parsed() -> None:
    args = launch.parse_args(["--keep", "--env-file", ".env", "--no-open"])
    assert (args.keep, args.env_file, args.open) == (True, Path(".env"), False)


def test_keep_without_demo_data_stops_with_a_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(launch, "TOKENS_FILE", tmp_path / "tokens.json")
    assert launch.main(["--keep", "--no-open"]) == 1
    assert "KEEP=1 but there is no demo data yet" in capsys.readouterr().out


def test_a_missing_key_file_stops_before_anything_starts(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert launch.main(["--env-file", "no-such-file.env", "--no-open"]) == 1
    out = capsys.readouterr().out
    assert "ENV_FILE not found" in out and "seeding" not in out


# --- children: ready, exit and stop ---


def _child(code: str) -> Child:
    return Child("api", [sys.executable, "-c", code], dict(os.environ))


def test_a_child_that_exits_before_answering_is_named_with_its_exit_code() -> None:
    child = _child("raise SystemExit(3)")
    child.start(subprocess.DEVNULL)
    try:
        with pytest.raises(LaunchError, match="api exited with code 3 before it answered"):
            launch.wait_ready([(child, lambda: False)], timeout=30, interval=0.05)
    finally:
        launch.stop([child])


def test_watch_reports_which_child_exited_and_how() -> None:
    child = _child("raise SystemExit(5)")
    child.start()
    assert launch.watch([child], interval=0.05) == ("api", 5)


def test_stop_ends_the_whole_process_group_with_no_orphans(tmp_path: Path) -> None:
    pid_file = tmp_path / "grandchild.pid"
    code = (
        "import subprocess, sys, time;"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        f"open({str(pid_file)!r}, 'w').write(str(p.pid));"
        "time.sleep(60)"
    )
    child = _child(code)
    child.start()
    for _ in range(200):
        if pid_file.exists() and pid_file.read_text():
            break
        launch.time.sleep(0.05)
    grandchild = int(pid_file.read_text())
    launch.stop([child], timeout=5)
    assert child.exit_code() is not None
    for _ in range(100):
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            break
        launch.time.sleep(0.05)
    else:
        pytest.fail("the grandchild outlived the stop")


# --- make demo-warm ---


class _Embedder:
    fail = False

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise OSError(f"network down {FAKE_KEY}")
        return [[0.0] * 384]


def test_demo_warm_fills_the_lasting_folder_and_never_prints_error_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.llm import embeddings
    from scripts.demo import warm

    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "recorded")  # so the teardown restores it
    monkeypatch.delenv("FASTEMBED_CACHE_PATH")
    monkeypatch.setattr(embeddings, "LocalEmbedder", _Embedder)
    assert warm.main() == 0
    assert os.environ["FASTEMBED_CACHE_PATH"] == str(launch.FASTEMBED_DIR)
    assert "ready (384 dimensions)" in capsys.readouterr().out
    monkeypatch.setattr(_Embedder, "fail", True)
    assert warm.main() == 1
    out = capsys.readouterr().out
    assert "failed (OSError)" in out and FAKE_KEY not in out


# --- one UI: the API and the web UI (ADR-169) ---


def test_make_demo_starts_the_api_and_the_web_ui_and_opens_the_web_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tokens = tmp_path / "tokens.json"
    tokens.write_text("{}", encoding="utf-8")
    started: list[Child] = []
    waited: list[str] = []
    opened: list[str] = []

    def pick(preferred: int, *, taken: tuple[int, ...] = (), **_: Any) -> int:
        return preferred + 1 if preferred in taken else preferred

    def wait(checks: Any, timeout: float = 0, interval: float = 0) -> None:
        waited.extend(child.name for child, _ in checks)

    monkeypatch.setattr(launch, "TOKENS_FILE", tokens)
    monkeypatch.setattr(launch, "pick_port", pick)
    monkeypatch.setattr(launch, "key_status", lambda *args, **kwargs: "not set")
    monkeypatch.setattr(Child, "start", lambda self, output=None: started.append(self))
    monkeypatch.setattr(launch, "wait_ready", wait)
    monkeypatch.setattr(launch, "watch", lambda children, interval=0.5: ("api", 9))
    monkeypatch.setattr(launch, "stop", lambda children, timeout=0: None)
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: opened.append(url) or True)

    assert launch.main(["--keep"]) == 1, "the API exiting ends the demo"
    assert [child.name for child in started] == ["api", "web UI"]
    assert waited == ["api", "web UI"], "both must answer before the summary"
    assert opened == ["http://127.0.0.1:8700"]
    web = started[1]
    assert web.env["WEB_API_URL"] == "http://127.0.0.1:8000"
    assert web.env["WEB_TOKENS_FILE"] == str(tokens)
    for child in started:
        assert "streamlit" not in " ".join(child.argv).lower()
    out = capsys.readouterr().out
    assert "Web UI:     http://127.0.0.1:8700" in out
    assert "api exited with code 9; stopping the web UI" in out


def test_the_launcher_has_no_streamlit_left() -> None:
    """ADR-169: the workbench was removed; nothing in the launcher can start it."""
    source = Path(launch.__file__).read_text(encoding="utf-8").lower()
    assert "streamlit" not in source and "workbench" not in source
    for name in ("workbench_env", "workbench_command", "workbench_ready", "OPEN_FIRST"):
        assert not hasattr(launch, name)
