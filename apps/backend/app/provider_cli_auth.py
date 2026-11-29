"""Browser-assisted sign-in for the Copilot and Cursor command-line providers."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

ProviderName = Literal["copilot_cli", "cursor_cli"]
LoginPhase = Literal["not_connected", "starting", "waiting", "connected", "failed"]
LOGIN_TIMEOUT_SECONDS = 900.0
LOGIN_INFO_TIMEOUT_SECONDS = 20.0
_ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
_GITHUB_CODE_RE = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b")
logger = logging.getLogger(__name__)


class ProviderCliAuthError(RuntimeError):
    """A provider CLI could not start or complete its sign-in flow."""


@dataclass
class _LoginAttempt:
    provider: ProviderName
    process: asyncio.subprocess.Process
    master_fd: int
    phase: LoginPhase = "starting"
    authorization_url: str | None = None
    user_code: str | None = None
    error_code: str | None = None
    started_at: float = field(default_factory=time.monotonic)
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    monitor: asyncio.Task[None] | None = None
    sent_git_answer: bool = False
    sent_auth_method_answer: bool = False
    sent_open_answer: bool = False
    fallback_enters: int = 0
    output: str = ""
    diagnostic_stage: str = "starting"


_attempts: dict[ProviderName, _LoginAttempt] = {}
_attempts_lock = asyncio.Lock()


def _safe_url(provider: ProviderName, output: str) -> str | None:
    if provider == "copilot_cli":
        # gh prints the verification URL separately from the one-time code,
        # and some versions omit it after a headless browser opener succeeds.
        # The device-code endpoint is fixed by GitHub's CLI flow.
        if "github.com/login/device" in output or _GITHUB_CODE_RE.search(output):
            return "https://github.com/login/device"
        return None

    for candidate in re.findall(r"https://[^\s\x1b\x07]+", output):
        candidate = candidate.rstrip(".,);'\"]}")
        try:
            parsed = urlsplit(candidate)
        except ValueError:
            continue
        if parsed.scheme == "https" and parsed.hostname in {
            "cursor.com",
            "authenticator.cursor.sh",
        }:
            return candidate
    return None


async def _read_fd(fd: int, timeout: float) -> bytes | None:
    """Read from a PTY asynchronously; ``None`` means the timeout elapsed."""
    loop = asyncio.get_running_loop()
    future: asyncio.Future[bytes] = loop.create_future()

    def readable() -> None:
        try:
            data = os.read(fd, 8192)
        except OSError:
            data = b""
        if not future.done():
            future.set_result(data)

    loop.add_reader(fd, readable)
    try:
        return await asyncio.wait_for(future, timeout=timeout)
    except TimeoutError:
        return None
    finally:
        loop.remove_reader(fd)


async def _cli_connected(provider: ProviderName) -> bool:
    command = (
        ("gh", "auth", "token") if provider == "copilot_cli" else ("agent", "status")
    )
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd="/tmp",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), timeout=10)
    except (FileNotFoundError, TimeoutError):
        return False
    if process.returncode != 0:
        return False
    result = output.decode("utf-8", "replace").strip()
    if provider == "copilot_cli":
        return bool(result)
    if re.search(
        r"\b(not logged in|not authenticated|no active session)\b", result, re.I
    ):
        return False
    return bool(
        re.search(r"\b(authenticated|logged in|login successful)\b", result, re.I)
    )


def _snapshot(
    attempt: _LoginAttempt | None, provider: ProviderName, connected: bool
) -> dict:
    if connected:
        return {
            "provider": provider,
            "phase": "connected",
            "connected": True,
            "authorization_url": None,
            "user_code": None,
            "error_code": None,
        }
    if attempt is None:
        return {
            "provider": provider,
            "phase": "not_connected",
            "connected": False,
            "authorization_url": None,
            "user_code": None,
            "error_code": None,
        }
    return {
        "provider": provider,
        "phase": attempt.phase,
        "connected": False,
        "authorization_url": attempt.authorization_url,
        "user_code": attempt.user_code,
        "error_code": attempt.error_code,
        "diagnostic_stage": attempt.diagnostic_stage,
    }


async def get_login_status(provider: ProviderName) -> dict:
    async with _attempts_lock:
        attempt = _attempts.get(provider)
    connected = await _cli_connected(provider)
    return _snapshot(attempt, provider, connected)


async def _monitor(attempt: _LoginAttempt) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + LOGIN_TIMEOUT_SECONDS
    try:
        while attempt.process.returncode is None:
            remaining = deadline - loop.time()
            if remaining <= 0:
                attempt.error_code = "login_expired"
                attempt.phase = "failed"
                attempt.process.kill()
                break
            data = await _read_fd(attempt.master_fd, min(remaining, 1.0))
            if data is None:
                # Some gh versions redraw a terminal selector without flushing
                # its updated prompt. After declining Git credential setup,
                # bounded Enter retries advance the default browser choices.
                if (
                    attempt.provider == "copilot_cli"
                    and attempt.sent_git_answer
                    and not attempt.user_code
                    and attempt.fallback_enters < 3
                ):
                    os.write(attempt.master_fd, b"\r")
                    attempt.fallback_enters += 1
                continue
            if not data:
                break

            attempt.output = (attempt.output + data.decode("utf-8", "replace"))[-20000:]
            readable_output = _ANSI_RE.sub("", attempt.output)
            diagnostic_stage = "output_received"

            # GitHub CLI asks whether to configure Git credentials. CVKA only
            # needs the Copilot token, so answer no without requiring Git in
            # the backend image.
            if (
                attempt.provider == "copilot_cli"
                and not attempt.sent_git_answer
                and re.search(
                    r"Authenticate Git with (?:your )?(?:GitHub )?credentials",
                    readable_output,
                    re.I,
                )
            ):
                # gh uses a terminal selection prompt. It needs time to render
                # the `No` selection after `n` before CR submits it; sending
                # both bytes together can leave the prompt waiting forever.
                os.write(attempt.master_fd, b"n")
                await asyncio.sleep(0.75)
                os.write(attempt.master_fd, b"\r")
                attempt.sent_git_answer = True
                diagnostic_stage = "git_auth_prompt_submitted"
            if (
                attempt.provider == "copilot_cli"
                and not attempt.sent_auth_method_answer
                and "How would you like to authenticate GitHub CLI?" in readable_output
                and "Login with a web browser" in readable_output
            ):
                # The default choice is the browser/device flow.
                await asyncio.sleep(0.2)
                os.write(attempt.master_fd, b"\r")
                attempt.sent_auth_method_answer = True
                diagnostic_stage = "browser_auth_method_submitted"
            if (
                attempt.provider == "copilot_cli"
                and not attempt.sent_open_answer
                and "Press Enter" in readable_output
            ):
                os.write(attempt.master_fd, b"\r")
                attempt.sent_open_answer = True
                diagnostic_stage = "browser_prompt_submitted"

            attempt.authorization_url = _safe_url(attempt.provider, readable_output)
            if attempt.provider == "copilot_cli":
                code = _GITHUB_CODE_RE.search(readable_output)
                attempt.user_code = code.group(0) if code else None
                if attempt.user_code:
                    diagnostic_stage = "device_code_received"
                elif attempt.sent_auth_method_answer:
                    diagnostic_stage = "waiting_for_device_code"

            if diagnostic_stage != attempt.diagnostic_stage:
                logger.warning(
                    "Provider CLI sign-in for %s reached stage %s",
                    attempt.provider,
                    diagnostic_stage,
                )
                attempt.diagnostic_stage = diagnostic_stage

            if attempt.authorization_url and (
                attempt.provider != "copilot_cli" or attempt.user_code
            ):
                attempt.phase = "waiting"
                attempt.ready.set()

        if attempt.process.returncode is None:
            await asyncio.wait_for(attempt.process.wait(), timeout=5)
        if attempt.process.returncode == 0 and await _cli_connected(attempt.provider):
            attempt.phase = "connected"
            attempt.error_code = None
        elif attempt.phase != "failed":
            attempt.phase = "failed"
            attempt.error_code = "login_failed"
    except asyncio.CancelledError:
        if attempt.process.returncode is None:
            attempt.process.kill()
            await attempt.process.wait()
        raise
    except Exception:
        logger.exception("Provider CLI sign-in monitor failed for %s", attempt.provider)
        attempt.phase = "failed"
        attempt.error_code = "login_failed"
        if attempt.process.returncode is None:
            attempt.process.kill()
            await attempt.process.wait()
    finally:
        attempt.ready.set()
        try:
            os.close(attempt.master_fd)
        except OSError:
            pass


async def start_login(provider: ProviderName) -> dict:
    """Start browser sign-in and return the URL/code needed to finish it."""
    async with _attempts_lock:
        current = _attempts.get(provider)
        if current and current.monitor and not current.monitor.done():
            return _snapshot(current, provider, False)

    if await _cli_connected(provider):
        async with _attempts_lock:
            _attempts.pop(provider, None)
        return _snapshot(None, provider, True)

    if os.name == "nt":
        raise ProviderCliAuthError(
            "Browser sign-in from this backend requires a POSIX host."
        )

    import pty

    master_fd, slave_fd = pty.openpty()
    environment = os.environ.copy()
    if provider == "copilot_cli":
        args = [
            "gh",
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--git-protocol",
            "https",
        ]
        environment["BROWSER"] = "true"
    else:
        args = ["agent", "login"]
        environment["NO_OPEN_BROWSER"] = "1"

    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            cwd="/tmp",
            env=environment,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            start_new_session=True,
        )
    except FileNotFoundError as error:
        os.close(master_fd)
        os.close(slave_fd)
        raise ProviderCliAuthError(
            "Provider CLI is not installed on the backend."
        ) from error
    except Exception:
        os.close(master_fd)
        os.close(slave_fd)
        raise
    finally:
        try:
            os.close(slave_fd)
        except OSError:
            pass

    attempt = _LoginAttempt(provider=provider, process=process, master_fd=master_fd)
    async with _attempts_lock:
        _attempts[provider] = attempt
    attempt.monitor = asyncio.create_task(_monitor(attempt))
    try:
        await asyncio.wait_for(attempt.ready.wait(), timeout=LOGIN_INFO_TIMEOUT_SECONDS)
    except TimeoutError:
        # Keep the monitor running so it can still capture a slow CLI startup.
        pass
    return _snapshot(attempt, provider, False)
