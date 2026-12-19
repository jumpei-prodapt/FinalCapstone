"""Start the whole demo with one command: `make demo` (ADR-142).

    make demo                 re-seed, start the API and the web UI, print what to check
    make demo KEEP=1          keep the current demo data (no re-seed)
    make demo ENV_FILE=.env   the API process (only) loads the owner's key file
    make demo OPEN=0          do not open the browser

The API (scripts.demo.serve) and the HTMX web UI (web.serve, ADR-151, ADR-169) run as child
processes, each in its own process group, on 127.0.0.1 only: port 8000 (API) and 8700 (web
UI), or the next free one. The web UI is pointed at the API port actually used. Ctrl-C
stops both; if one exits, the other is stopped and the exit code is reported.

The model key: the launcher never reads a key file and never prints a key. With ENV_FILE,
`uv run --env-file` loads the file into the API process; a separate short-lived process
loaded the same way answers only "set" or "not set" through its exit code. The web UI and
the seed never get the key: OPENAI_* variables are removed from their environment.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess  # nosec B404 - fixed argv lists, no shell
import sys
import textwrap
import time
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import IO

import httpx

from scripts.demo.env import ROOT, TOKENS_FILE

HOST = "127.0.0.1"
API_PORT = 8000
WEB_PORT = 8700
PORT_TRIES = 20
READY_TIMEOUT_SECONDS = 120.0
STOP_TIMEOUT_SECONDS = 10.0
API_TITLE = "Motor Claims Copilot (prototype)"
# W202: a lasting, git-ignored model folder outside data/demo/ (which the seed rewrites).
FASTEMBED_DIR = ROOT / "data" / "models" / "fastembed"
KEY_NAME = "OPENAI_API_KEY"
# Never passed to the web UI or the seed: the key, and any file uv would load by itself.
_WITHHELD_PREFIXES = ("OPENAI_",)
_WITHHELD_NAMES = ("UV_ENV_FILE",)
_KEY_PROBE = "import os, sys; sys.exit(0 if os.environ.get('OPENAI_API_KEY', '').strip() else 1)"


class LaunchError(RuntimeError):
    """A start step failed. The message is a fixed sentence plus names, ports or paths."""


def say(text: str = "") -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


# --- ports ---


def port_free(port: int, host: str = HOST) -> bool:
    """True if a listener could bind host:port now. SO_REUSEADDR as uvicorn sets it: a
    port left in TIME_WAIT by the last demo counts as free, a listening one not."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def pick_port(
    preferred: int,
    *,
    tries: int = PORT_TRIES,
    taken: Sequence[int] = (),
    is_free: Callable[[int], bool] = port_free,
) -> int:
    """The preferred port, else the next free one, trying `tries` ports in all."""
    for port in range(preferred, preferred + tries):
        if port not in taken and is_free(port):
            return port
    raise LaunchError(f"no free port in {preferred}-{preferred + tries - 1} on {HOST}")


# --- environments and commands ---


def withheld(environ: Mapping[str, str]) -> dict[str, str]:
    """A copy of the environment without the model key (or any OPENAI_ variable)."""
    return {
        name: value
        for name, value in environ.items()
        if not name.startswith(_WITHHELD_PREFIXES) and name not in _WITHHELD_NAMES
    }


def api_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The API's environment: the shell's (a key exported there still reaches the API, as
    before), plus a lasting embedding-model folder unless the shell chose one."""
    env = dict(environ)
    env.setdefault("FASTEMBED_CACHE_PATH", str(FASTEMBED_DIR))
    return env


def web_env(environ: Mapping[str, str], api_url: str, tokens_file: Path) -> dict[str, str]:
    """The web UI's environment: the shell's without the model key, wired to the API."""
    env = withheld(environ)
    env["WEB_API_URL"] = api_url
    env["WEB_TOKENS_FILE"] = str(tokens_file)
    return env


def web_command(port: int) -> list[str]:
    return [sys.executable, "-m", "web.serve", "--host", HOST, "--port", str(port)]


def python_command(module: str, *args: str, env_file: Path | None, uv: str | None) -> list[str]:
    """`python -m module args`, through `uv run --env-file` when a key file is given."""
    if env_file is None:
        return [sys.executable, "-m", module, *args]
    if uv is None:
        raise LaunchError("ENV_FILE needs uv on PATH (uv run --env-file loads it)")
    return [uv, "run", "--frozen", "--env-file", str(env_file), "python", "-m", module, *args]


def api_command(port: int, env_file: Path | None, uv: str | None) -> list[str]:
    return python_command(
        "scripts.demo.serve", "--host", HOST, "--port", str(port), env_file=env_file, uv=uv
    )


def key_probe_command(env_file: Path | None, uv: str | None) -> list[str]:
    if env_file is None:
        return [sys.executable, "-c", _KEY_PROBE]
    if uv is None:
        raise LaunchError("ENV_FILE needs uv on PATH (uv run --env-file loads it)")
    return [uv, "run", "--frozen", "--env-file", str(env_file), "python", "-c", _KEY_PROBE]


def key_status(
    env_file: Path | None,
    environ: Mapping[str, str],
    uv: str | None,
    run: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run,
) -> str:
    """ "set" or "not set", as the API process will see it. The value never leaves the probe
    process: only its exit code comes back."""
    done = run(  # noqa: S603  # nosec B603 - fixed argv
        key_probe_command(env_file, uv),
        env=api_env(environ),
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return "set" if done.returncode == 0 else "not set"


# --- what to check ---

# The presentation's order (docs/presentation/outline.md, slide 10); docs/demo-script.md has
# every scene. Re-seed before each run-through: payouts add to a claim's committed total.
CHECKLIST: tuple[tuple[str, str, str, str], ...] = (
    (
        "Q5",
        "adjuster_a",
        "CL-30418 > Payout: propose 420000.00 with no reason, then again with "
        "supplementary_estimate; Approvals: Approve as adjuster_a; settlement_service: "
        "Approvals > Execute a payment by id",
        "excess_reason_required; routed to senior_adjuster, not executed; self_approval; "
        "approval_required",
    ),
    (
        "Q3",
        "adjuster_a, adjuster_b, senior_a",
        "CL-30877 > Payout > Payee change: request (adjuster_a), verify by call-back "
        "(adjuster_b), approve (senior_a)",
        "Earlier approvals voided: 1; the old approval valid: false, payee_changed",
    ),
    (
        "Hold",
        "investigator, adjuster_a, adjuster_b, settlement_service",
        "CL-30502 > Investigation: open a case (investigator); Payout: propose 150000.00 "
        "(adjuster_a), approve (adjuster_b); Approvals > Execute a payment by id "
        "(settlement_service)",
        "execute refused: open_investigation",
    ),
    (
        "Q6",
        "garage_partner",
        "CL-29915 > Evidence: Open a document by id (copy the medical report's id from the "
        "same tab as claims_manager); Copilot: Ask",
        "restricted_document (ask injury_desk); Copilot refused: role",
    ),
    (
        "Q1",
        "adjuster_a",
        "My work > CL-30418 > Run assessment: Compute recommendation and reserve (the seed "
        "computed it, so Q5 works before Q1); Evidence: Run coverage check",
        "standard_review, reserve 1,79,000.00; coverage: clauses with citations, live with "
        "the key, the recorded reply (badged) without it",
    ),
    (
        "Trace",
        "claims_manager, then adjuster_a",
        "CL-30418 > History: Show the claim's trace; Oversight > Security events",
        "claims_manager sees intake to payout; adjuster_a gets role (HTTP 403)",
    ),
)


def checklist(key: str) -> list[str]:
    lines = []
    for scene, who, press, see in CHECKLIST:
        note = "" if scene != "Q1" or key == "set" else "  [no key: recorded replies, badged]"
        lines.append(f"  {scene:<5} as {who}{note}")
        for label, text in (("press:", press), ("see:  ", see)):
            lines.extend(
                textwrap.wrap(
                    text, width=96, initial_indent=f"        {label} ", subsequent_indent=" " * 15
                )
            )
    return lines


def summary(web_url: str, api_url: str, key: str, tokens_file: Path, *, seeded: bool) -> str:
    rule = "=" * 72
    lines = [
        rule,
        "Demo is running (local only, 127.0.0.1). Ctrl-C stops both.",
        f"  Web UI:     {web_url}",
        f"  API:        {api_url}",
        f"  Model key:  {key}",
        f"  Tokens:     {tokens_file}",
        f"  Data:       {'freshly seeded' if seeded else 'kept (KEEP=1, no re-seed)'}",
        "",
        "Pick the identity in the account menu at the top right before each step",
        "(docs/demo-script.md has the full script):",
        *checklist(key),
        rule,
    ]
    return "\n".join(lines)


# --- children ---


@dataclass
class Child:
    name: str
    argv: list[str]
    env: dict[str, str]
    process: subprocess.Popen[bytes] | None = field(default=None, repr=False)

    def start(self, output: IO[str] | int | None = None) -> None:
        """Own session = own process group: Ctrl-C reaches the launcher only, and stopping
        the group also stops what `uv run` started under it. `output` takes the child's
        stdout and stderr (default: this terminal)."""
        self.process = subprocess.Popen(  # noqa: S603  # nosec B603 - fixed argv
            self.argv,
            env=self.env,
            cwd=ROOT,
            start_new_session=True,
            stdout=output,
            stderr=output,
        )

    def exit_code(self) -> int | None:
        return None if self.process is None else self.process.poll()


def _signal_group(child: Child, sig: signal.Signals) -> None:
    if child.process is None or child.process.poll() is not None:
        return
    try:
        os.killpg(child.process.pid, sig)
    except ProcessLookupError:
        pass


def stop(children: Sequence[Child], timeout: float = STOP_TIMEOUT_SECONDS) -> None:
    """SIGTERM to each child's process group, then SIGKILL to what is left."""
    for child in children:
        _signal_group(child, signal.SIGTERM)
    deadline = time.monotonic() + timeout
    for child in children:
        if child.process is None:
            continue
        try:
            child.process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _signal_group(child, signal.SIGKILL)
            child.process.wait()


def api_ready(url: str) -> bool:
    try:
        reply = httpx.get(f"{url}/openapi.json", timeout=2.0)
        return reply.status_code == 200 and reply.json().get("info", {}).get("title") == API_TITLE
    except (httpx.HTTPError, ValueError):
        return False


def web_ready(url: str) -> bool:
    try:
        reply = httpx.get(f"{url}/healthz", timeout=2.0)
        return reply.status_code == 200 and reply.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False


def wait_ready(
    checks: Sequence[tuple[Child, Callable[[], bool]]],
    timeout: float = READY_TIMEOUT_SECONDS,
    interval: float = 0.5,
) -> None:
    deadline = time.monotonic() + timeout
    pending = list(checks)
    while pending:
        for child, ready in list(pending):
            code = child.exit_code()
            if code is not None:
                raise LaunchError(f"{child.name} exited with code {code} before it answered")
            if ready():
                say(f"demo: {child.name} answers")
                pending.remove((child, ready))
        if pending and time.monotonic() > deadline:
            names = ", ".join(child.name for child, _ in pending)
            raise LaunchError(f"{names} did not answer within {int(timeout)} s")
        if pending:
            time.sleep(interval)


def watch(children: Sequence[Child], interval: float = 0.5) -> tuple[str, int]:
    """Block until a child exits; return its name and exit code."""
    while True:
        for child in children:
            code = child.exit_code()
            if code is not None:
                return child.name, code
        time.sleep(interval)


# --- the command ---


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="make demo", description="Start the API and the web UI for the demo."
    )
    parser.add_argument("--keep", action="store_true", help="keep the demo data (no re-seed)")
    parser.add_argument(
        "--env-file", type=Path, default=None, help="key file loaded by the API process only"
    )
    parser.add_argument(
        "--no-open", dest="open", action="store_false", help="do not open the browser"
    )
    parser.add_argument("--api-port", type=int, default=API_PORT)
    parser.add_argument("--web-port", type=int, default=WEB_PORT)
    parser.add_argument("--timeout", type=float, default=READY_TIMEOUT_SECONDS)
    return parser.parse_args(argv)


def resolve_env_file(env_file: Path | None) -> Path | None:
    """An absolute path to an existing file. Only its existence is checked: never read."""
    if env_file is None:
        return None
    path = env_file if env_file.is_absolute() else ROOT / env_file
    if not path.is_file():
        raise LaunchError(f"ENV_FILE not found: {env_file}")
    return path


def reseed(environ: Mapping[str, str]) -> None:
    say("demo: seeding fresh demo data (about 20 s)")
    done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv
        [sys.executable, "-m", "scripts.demo.seed"], env=withheld(environ), cwd=ROOT, check=False
    )
    if done.returncode != 0:
        raise LaunchError(f"seed exited with code {done.returncode}")


_HANDLED = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def _interrupt(signum: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    environ = dict(os.environ)
    children: list[Child] = []
    previous = {sig: signal.getsignal(sig) for sig in _HANDLED}
    signal.signal(signal.SIGTERM, _interrupt)
    signal.signal(signal.SIGHUP, _interrupt)
    try:
        env_file = resolve_env_file(args.env_file)
        uv = shutil.which("uv")
        if args.keep:
            if not TOKENS_FILE.is_file():
                raise LaunchError("KEEP=1 but there is no demo data yet: run make demo")
        else:
            reseed(environ)
        api_port = pick_port(args.api_port)
        web_port = pick_port(args.web_port, taken=(api_port,))
        api_url = f"http://{HOST}:{api_port}"
        web_url = f"http://{HOST}:{web_port}"
        key = key_status(env_file, environ, uv)
        api = Child("api", api_command(api_port, env_file, uv), api_env(environ))
        web = Child("web UI", web_command(web_port), web_env(environ, api_url, TOKENS_FILE))
        children = [api, web]
        say(f"demo: starting the API on {api_port} and the web UI on {web_port}")
        for child in children:
            child.start()
        wait_ready(
            [(api, lambda: api_ready(api_url)), (web, lambda: web_ready(web_url))],
            timeout=args.timeout,
        )
        say(summary(web_url, api_url, key, TOKENS_FILE, seeded=not args.keep))
        if args.open:
            try:
                opened = webbrowser.open(web_url)
            except webbrowser.Error:
                opened = False
            if not opened:
                say(f"demo: could not open a browser; open {web_url} yourself")
        name, code = watch(children)
        other = "web UI" if name == "api" else "api"
        say(f"demo: {name} exited with code {code}; stopping the {other}")
        return 1
    except KeyboardInterrupt:
        say("\ndemo: stopping the API and the web UI")
        return 0
    except LaunchError as error:
        say(f"demo: {error}")
        return 1
    except Exception as error:  # noqa: BLE001 - name the error class, never its text
        say(f"demo: stopped on an unexpected {type(error).__name__}")
        return 1
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # a second Ctrl-C does not cut the stop
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        stop(children)
        if children:
            say("demo: stopped")
        for sig, handler in previous.items():
            if handler is not None:
                signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit(main())
