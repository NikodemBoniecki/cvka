"""Owned monitor servers with explicit, isolated settings and credentials."""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from app.config import settings
from e2e_monitor.bundle import Bundle

_REPO_BACKEND = Path(__file__).resolve().parents[1]
_REPO_ROOT = _REPO_BACKEND.parents[1]

# Only settings consumed by the flow are copied. OpenRouter credentials are
# passed only to the owned process environment. ChatGPT uses its existing
# encrypted session and shared refresh lock without copying rotating tokens.
_RUN_SETTINGS = frozenset(
    {
        "content_language",
        "ui_language",
        "enable_cover_letter",
        "enable_outreach_message",
        "enable_interview_prep",
        "default_prompt_id",
    }
)


def _port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


@dataclass
class Servers:
    bundle: Bundle
    backend_port: int = 8000
    frontend_port: int = 3000
    procs: list[subprocess.Popen[bytes]] = field(default_factory=list)
    log_files: list[Any] = field(default_factory=list)
    frontend_up: bool = False

    @property
    def api_base(self) -> str:
        return f"http://127.0.0.1:{self.backend_port}/api/v1"

    @property
    def frontend_url(self) -> str:
        return f"http://127.0.0.1:{self.frontend_port}"

    def _wait(self, url: str, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if any(proc.poll() is not None for proc in self.procs):
                return False
            try:
                if httpx.get(url, timeout=2.0).status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        return False

    def _prepare_environment(self) -> dict[str, str]:
        from app.config_cache import invalidate_config_cache, load_config
        from app.llm import get_llm_config

        invalidate_config_cache()
        stored = load_config()
        selected = get_llm_config()
        config = {key: stored[key] for key in _RUN_SETTINGS if key in stored}
        config.update(
            {
                "provider": selected.provider,
                "model": selected.model,
                "reasoning_effort": selected.reasoning_effort,
            }
        )
        self.bundle.data_dir.mkdir(parents=True, exist_ok=True)
        (self.bundle.data_dir / "config.json").write_text(
            json.dumps(config), encoding="utf-8"
        )
        # Do not inherit provider credentials or dotenv overrides. The child
        # receives only its selected OpenRouter key. ChatGPT's encrypted token
        # file and refresh lock stay in the user's auth directory so two
        # processes cannot race a rotating refresh token.
        env = {
            key: os.environ[key]
            for key in (
                "PATH",
                "HOME",
                "HTTP_PROXY",
                "HTTPS_PROXY",
                "ALL_PROXY",
                "http_proxy",
                "https_proxy",
                "all_proxy",
                "SSL_CERT_FILE",
                "SSL_CERT_DIR",
                "REQUESTS_CA_BUNDLE",
                "CURL_CA_BUNDLE",
                "NODE_EXTRA_CA_CERTS",
                "SYSTEMROOT",
                "TMPDIR",
                "LANG",
                "LITELLM_LOCAL_MODEL_COST_MAP",
            )
            if key in os.environ
        }
        env.update(
            {
                "DATA_DIR": str(self.bundle.data_dir),
                "LLM_PROVIDER": selected.provider,
                "LLM_MODEL": selected.model,
                "REASONING_EFFORT": selected.reasoning_effort or "",
                "OPENROUTER_API_KEY": (
                    selected.api_key if selected.provider == "openrouter" else ""
                ),
                "FRONTEND_BASE_URL": self.frontend_url,
                "NO_PROXY": ",".join(
                    filter(
                        None,
                        [
                            os.environ.get("NO_PROXY", os.environ.get("no_proxy", "")),
                            "127.0.0.1",
                            "localhost",
                        ],
                    )
                ),
            }
        )
        if selected.provider == "chatgpt":
            env["CHATGPT_AUTH_DATA_DIR"] = str(settings.chatgpt_auth_dir)
        return env

    def _open_process_log(self, name: str) -> Any:
        path = self.bundle.logs_dir / name
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.fchmod(descriptor, 0o600)
            return os.fdopen(descriptor, "w")
        except BaseException:
            os.close(descriptor)
            raise

    def boot(self, *, with_frontend: bool = True) -> dict[str, bool]:
        try:
            if not _port_is_free(self.backend_port):
                raise RuntimeError(
                    f"Backend port {self.backend_port} is already in use; monitor requires its own port."
                )
            env = self._prepare_environment()
            be_log = self._open_process_log("backend.log")
            self.log_files.append(be_log)
            self.procs.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(self.backend_port),
                    ],
                    cwd=_REPO_BACKEND,
                    stdout=be_log,
                    stderr=subprocess.STDOUT,
                    env=env,
                    start_new_session=os.name != "nt",
                )
            )
            if not self._wait(f"{self.api_base}/health", timeout_s=60):
                raise RuntimeError("Isolated backend did not become healthy.")
            if with_frontend and shutil.which("node") and shutil.which("npm"):
                # An existing frontend may proxy another database. Never reuse it.
                if not _port_is_free(self.frontend_port):
                    raise RuntimeError(
                        f"Frontend port {self.frontend_port} is already in use; monitor requires its own port."
                    )
                fe_log = self._open_process_log("frontend.log")
                self.log_files.append(fe_log)
                # The frontend does not need backend credentials. In
                # particular, never put the selected OpenRouter key or path to
                # the user's encrypted ChatGPT session in the Node process.
                frontend_env = {
                    key: value
                    for key, value in env.items()
                    if key not in {"OPENROUTER_API_KEY", "CHATGPT_AUTH_DATA_DIR"}
                }
                frontend_env.update(
                    {
                        "NEXT_PUBLIC_API_URL": self.api_base.removesuffix("/api/v1"),
                        "BACKEND_ORIGIN": self.api_base.removesuffix("/api/v1"),
                    }
                )
                self.procs.append(
                    subprocess.Popen(
                        ["npm", "run", "dev", "--", "--port", str(self.frontend_port)],
                        cwd=_REPO_ROOT / "apps" / "frontend",
                        stdout=fe_log,
                        stderr=subprocess.STDOUT,
                        env=frontend_env,
                        start_new_session=os.name != "nt",
                    )
                )
                self.frontend_up = self._wait(self.frontend_url, timeout_s=120)
                if not self.frontend_up:
                    raise RuntimeError("Isolated frontend did not become healthy.")
            return {"frontend_up": self.frontend_up}
        except BaseException:
            self.teardown()
            raise

    def teardown(self) -> None:
        for proc in reversed(self.procs):
            if os.name != "nt" and isinstance(proc.pid, int):
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            elif os.name == "nt" and isinstance(proc.pid, int):
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                )
            elif proc.poll() is None:
                proc.terminate()
        for proc in reversed(self.procs):
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
            finally:
                # npm may exit before its Next descendant. Reap the whole
                # owned session, including children that ignored SIGTERM.
                if os.name != "nt" and isinstance(proc.pid, int):
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
        self.procs.clear()
        for log in self.log_files:
            log.close()
        self.log_files.clear()
        self.frontend_up = False
