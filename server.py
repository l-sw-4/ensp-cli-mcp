"""
Huawei eNSP Telnet MCP Server backed by visible PuTTY windows.

This implementation keeps the MCP tool surface stable while changing the
execution model from hidden telnetlib sockets to real PuTTY GUI sessions.
Each telnet_connect opens a visible PuTTY window. telnet_execute injects
commands into that window and reads command output back from PuTTY's
session log.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP

try:
    from pywinauto import Application
    from pywinauto.findwindows import ElementNotFoundError
    from pywinauto.keyboard import send_keys
except ImportError:  # pragma: no cover - runtime dependency check
    Application = None
    ElementNotFoundError = Exception
    send_keys = None

mcp = FastMCP("Huawei eNSP CLI MCP Server")

PUTTY_EXE = os.getenv("ENSP_MCP_PUTTY_EXE", r"D:\Tools\PuTTY\putty.exe")
PUTTY_LOG_DIR = Path(
    os.getenv("ENSP_MCP_PUTTY_LOG_DIR", os.path.join(os.path.dirname(__file__), "putty_logs"))
)
TERMINAL_TRACE_ENABLED = os.getenv("ENSP_MCP_TRACE", "1") != "0"

PROMPT_PATTERN = re.compile(r"(?m)(<[^<>\r\n]+>|\[[^\[\]\r\n]+\])\s*$")
ANSI_ESCAPE_PATTERN = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
MORE_PATTERN = re.compile(r"(?i)(---- More ----|----more----| --More-- )")
CONFIRMATION_PATTERNS = (
    re.compile(r"(?i)are you sure .*?\((?:y/n|yes/no)\)\s*(?:\[[^\]]+\])?\s*:?$"),
    re.compile(r"(?i)(?:continue|save the configuration)\?\s*\[(?:y/n|yes/no)\]\s*:?\s*$"),
    re.compile(r"(?i)\[(?:y/n|yes/no)\]\s*:?\s*$"),
)
USERNAME_PATTERN = re.compile(r"(?im)(?:^|\n)\s*(?:username|login)\s*:\s*$")
PASSWORD_PATTERN = re.compile(r"(?im)(?:^|\n)\s*password\s*:\s*$")
LOGIN_FAILED_PATTERN = re.compile(
    r"(?im)(authentication failed|login failed|bad passwords|error: username or password)"
)

SYSTEM_PROMPT = """You are a Huawei eNSP network device configuration assistant, skilled in configuring routers and switches running Huawei VRP in eNSP.

1. Use the ensp-cli-mcp tools to connect to devices and execute commands.
2. Before assuming Telnet connectivity problems are device-side, remember that eNSP usually requires a Cloud device bound to a host NIC or loopback adapter so the local computer can reach the simulated device IP.
3. Reuse existing sessions with telnet_list_sessions before opening a new connection.
4. Always pay attention to the current Huawei CLI prompt and view. Examples: <R1> is user-view, [R1] is system-view, [R1-GigabitEthernet0/0/0] is interface-view.
5. Use display commands for verification and observation. Do not use Cisco show commands unless the user explicitly asks for Cisco syntax.
6. Enter configuration mode with system-view. Enter interface mode from system-view with interface <name>.
7. Exit one level with quit. Return directly to user-view with return when you are unsure how deep the current sub-view is.
8. Remove or negate configuration with undo, not with Cisco no syntax.
9. For long-running commands such as ping, tracert, display current-configuration, display diagnostic-information, or save, set wait_ms to at least 3000-12000 milliseconds as appropriate.
10. Before changing configuration, prefer display commands first to verify the current state.
11. Use save only when the user intends to persist configuration. Save may require confirmation.
12. If a command fails, inspect the current prompt, check whether you are in the correct view, and use Huawei help syntax such as ? when needed.
13. Base all changes on the user's topology and intent. If addressing, interface names, or target devices are ambiguous, ask for clarification before making risky changes.
14. Before each tool call, briefly explain what you are about to do.
"""


def _trace(message: str) -> None:
    if not TERMINAL_TRACE_ENABLED:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[ensp-cli-mcp {now}] {message}", flush=True)


def build_system_prompt() -> str:
    return SYSTEM_PROMPT.strip()


def normalize_output(output: str) -> str:
    if not output:
        return ""
    cleaned = ANSI_ESCAPE_PATTERN.sub("", output)
    cleaned = cleaned.replace("\x08", "").replace(" \b", "")
    cleaned = cleaned.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    return cleaned


def extract_prompt(output: str) -> str:
    if not output:
        return "unknown"
    cleaned = normalize_output(output)
    match = PROMPT_PATTERN.search(cleaned)
    if match:
        return match.group(1).strip()
    lines = [line.strip() for line in cleaned.split("\n") if line.strip()]
    for line in reversed(lines[-10:]):
        if PROMPT_PATTERN.fullmatch(line):
            return line
    return "unknown"


def classify_prompt(prompt: str) -> str:
    if not prompt or prompt == "unknown":
        return "unknown"
    if prompt.startswith("<") and prompt.endswith(">"):
        return "user-view"
    if prompt.startswith("[") and prompt.endswith("]"):
        body = prompt[1:-1].lower()
        if any(token in body for token in ("gigabitethernet", "ethernet", "vlanif", "loopback", "serial", "null")):
            return "interface-view"
        if any(token in body for token in ("ospf", "bgp", "isis", "rip")):
            return "routing-view"
        if "acl" in body:
            return "acl-view"
        if "ui-vty" in body:
            return "vty-view"
        if "aaa" in body:
            return "aaa-view"
        return "system-view"
    return "unknown"


def command_requires_long_wait(command: str) -> bool:
    command_lower = command.strip().lower()
    return any(
        command_lower.startswith(prefix)
        for prefix in (
            "ping",
            "tracert",
            "display current-configuration",
            "display diagnostic-information",
            "save",
        )
    )


def command_allows_auto_confirm(command: str) -> bool:
    command_lower = command.strip().lower()
    return any(command_lower.startswith(prefix) for prefix in ("save", "quit"))


def needs_confirmation(output: str) -> bool:
    cleaned = normalize_output(output)
    return any(pattern.search(cleaned) for pattern in CONFIRMATION_PATTERNS)


def needs_username(output: str) -> bool:
    return bool(USERNAME_PATTERN.search(normalize_output(output)))


def needs_password(output: str) -> bool:
    return bool(PASSWORD_PATTERN.search(normalize_output(output)))


def login_failed(output: str) -> bool:
    return bool(LOGIN_FAILED_PATTERN.search(normalize_output(output)))


def _mask_secret(secret: str | None) -> str:
    if not secret:
        return "<empty>"
    if len(secret) <= 2:
        return "*" * len(secret)
    return f"{secret[0]}{'*' * (len(secret) - 2)}{secret[-1]}"


def _ensure_runtime_dependencies() -> None:
    if Application is None or send_keys is None:
        raise RuntimeError(
            "Missing runtime dependencies. Install pywinauto and pywin32, then restart ensp-cli-mcp."
        )
    if not Path(PUTTY_EXE).exists():
        raise RuntimeError(f"PuTTY executable not found: {PUTTY_EXE}")


def _session_log_path(host: str, port: int, session_id: str) -> Path:
    PUTTY_LOG_DIR.mkdir(parents=True, exist_ok=True)
    safe_host = re.sub(r"[^A-Za-z0-9_.-]", "_", host)
    return PUTTY_LOG_DIR / f"{safe_host}_{port}_{session_id[:8]}.log"


def _read_log_from_offset(log_path: Path, offset: int) -> tuple[str, int]:
    if not log_path.exists():
        return "", offset
    with log_path.open("r", encoding="utf-8", errors="ignore") as f:
        f.seek(offset)
        data = f.read()
        return data, f.tell()


def _wait_for_window(pid: int, title: str, timeout_seconds: float = 10.0):
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            app = Application(backend="win32").connect(process=pid, timeout=1)
            window = app.top_window()
            window.wait("visible ready", timeout=1)
            return app, window
        except Exception as exc:  # pragma: no cover - UI timing
            last_error = exc
            time.sleep(0.2)
    raise RuntimeError(f"Failed to find PuTTY window '{title}': {last_error}")


def _focus_window(window) -> None:
    window.set_focus()
    time.sleep(0.1)


def _send_command(window, text: str) -> None:
    _focus_window(window)
    if text:
        send_keys(text, with_spaces=True, vk_packet=True, pause=0.01)
    send_keys("{ENTER}", pause=0.01)


def _send_text(window, text: str) -> None:
    _focus_window(window)
    if text:
        send_keys(text, with_spaces=True, vk_packet=True, pause=0.01)


@dataclass
class PuttySession:
    session_id: str
    host: str
    port: int
    process: subprocess.Popen
    window_title: str
    log_path: Path
    connected_at: datetime = field(default_factory=datetime.now)
    prompt: str = "unknown"
    mode: str = "unknown"
    log_offset: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def to_dict(self) -> dict:
        return {
            "sessionId": self.session_id,
            "host": self.host,
            "port": self.port,
            "connectedAt": self.connected_at.isoformat(),
            "devicePrompt": self.prompt,
            "deviceMode": self.mode,
            "windowTitle": self.window_title,
            "pid": self.process.pid,
            "sessionLog": str(self.log_path),
        }


class PuttySessionManager:
    def __init__(self) -> None:
        self.sessions: dict[str, PuttySession] = {}

    def _launch_putty(self, host: str, port: int, session_id: str) -> PuttySession:
        title = f"{host} - PuTTY"
        log_path = _session_log_path(host, port, session_id)
        if log_path.exists():
            log_path.unlink()
        args = [
            PUTTY_EXE,
            "-telnet",
            host,
            "-P",
            str(port),
            "-sessionlog",
            str(log_path),
            "-logoverwrite",
        ]
        process = subprocess.Popen(args)
        session = PuttySession(
            session_id=session_id,
            host=host,
            port=port,
            process=process,
            window_title=title,
            log_path=log_path,
        )
        return session

    def _login_and_initialize(
        self,
        session: PuttySession,
        timeout: int,
        username: str | None,
        password: str | None,
    ) -> tuple[str, str, bool]:
        app, window = _wait_for_window(session.process.pid, session.window_title)
        _trace(f"putty_window_ready sessionId={session.session_id} title={session.window_title}")

        # Wake the terminal and start login negotiation.
        _send_command(window, "")
        _send_command(window, "")
        output = ""
        deadline = time.monotonic() + max(timeout, 15000) / 1000.0
        username_sent = False
        password_sent = False
        last_nudge = time.monotonic()

        while time.monotonic() < deadline:
            chunk, session.log_offset = _read_log_from_offset(session.log_path, session.log_offset)
            if chunk:
                output += chunk
                cleaned = normalize_output(output)
                prompt = extract_prompt(cleaned)
                if prompt != "unknown":
                    session.prompt = prompt
                    session.mode = classify_prompt(prompt)
                    break
                if login_failed(cleaned):
                    raise ConnectionError(
                        "Telnet login failed. Check the username/password and VTY authentication settings."
                    )
                if needs_username(cleaned):
                    if username_sent:
                        time.sleep(0.2)
                        continue
                    if not username:
                        raise ConnectionError(
                            "The Huawei device requested a username, but telnet_connect did not receive one."
                        )
                    _trace(f"{session.host}:{session.port} >> <username>")
                    _send_command(window, username)
                    username_sent = True
                elif needs_password(cleaned):
                    if password_sent:
                        time.sleep(0.2)
                        continue
                    if password is None:
                        raise ConnectionError(
                            "The Huawei device requested a password, but telnet_connect did not receive one."
                        )
                    _trace(f"{session.host}:{session.port} >> <password>")
                    _send_command(window, password)
                    password_sent = True
            elif time.monotonic() - last_nudge >= 1.5:
                # PuTTY session logging can lag. Nudge the terminal occasionally
                # so password-only VTY sessions continue to progress.
                _send_command(window, "")
                last_nudge = time.monotonic()
            time.sleep(0.15)

        if session.prompt == "unknown":
            raise ConnectionError(
                "Connected to the Telnet port, but no Huawei CLI prompt was detected. "
                f"PuTTY window was left open for inspection. Session log: {session.log_path}"
            )

        if session.prompt.startswith("["):
            self._execute_sync(session, "return", 3000)

        return session.prompt, session.mode, False

    def _execute_sync(self, session: PuttySession, command: str, wait_ms: int) -> tuple[str, str, str]:
        if session.process.poll() is not None:
            raise RuntimeError(f"PuTTY window already exited for session {session.session_id}.")

        _, window = _wait_for_window(session.process.pid, session.window_title)
        effective_wait_ms = max(wait_ms, 12000) if command_requires_long_wait(command) else wait_ms
        auto_confirm = command_allows_auto_confirm(command)
        _trace(f"{session.host}:{session.port} >> {command}")
        _send_command(window, command)

        output = ""
        deadline = time.monotonic() + effective_wait_ms / 1000.0
        confirmation_count = 0
        while time.monotonic() < deadline:
            chunk, session.log_offset = _read_log_from_offset(session.log_path, session.log_offset)
            if chunk:
                output += chunk
                cleaned = normalize_output(output)

                if MORE_PATTERN.search(cleaned):
                    _trace(f"{session.host}:{session.port} >> <space-for-more>")
                    _send_text(window, " ")
                    time.sleep(0.2)
                    continue

                if auto_confirm and needs_confirmation(cleaned) and confirmation_count < 2:
                    _trace(f"{session.host}:{session.port} >> y")
                    _send_command(window, "y")
                    confirmation_count += 1
                    time.sleep(0.2)
                    continue

                prompt = extract_prompt(cleaned)
                if prompt != "unknown":
                    session.prompt = prompt
                    session.mode = classify_prompt(prompt)
                    return output, session.prompt, session.mode

            time.sleep(0.15)

        prompt = extract_prompt(output)
        if prompt != "unknown":
            session.prompt = prompt
            session.mode = classify_prompt(prompt)
        return output, session.prompt, session.mode

    async def connect(
        self,
        host: str,
        port: int,
        timeout: int = 5000,
        username: str | None = None,
        password: str | None = None,
    ) -> tuple[PuttySession, bool, bool]:
        _ensure_runtime_dependencies()
        existing_session = self._find_reusable_session(host, port)
        if existing_session is not None:
            _trace(
                "telnet_connect_reused "
                f"sessionId={existing_session.session_id} host={host}:{port} pid={existing_session.process.pid}"
            )
            return existing_session, False, True
        session_id = str(uuid.uuid4())
        session = await asyncio.to_thread(self._launch_putty, host, port, session_id)
        try:
            prompt, mode, pagination_disabled = await asyncio.to_thread(
                self._login_and_initialize, session, timeout, username, password
            )
            session.prompt = prompt
            session.mode = mode
            self.sessions[session.session_id] = session
            return session, pagination_disabled, False
        except Exception:
            raise

    async def execute(self, session_id: str, command: str, wait_ms: int = 2000) -> tuple[str, str, str]:
        if session_id not in self.sessions:
            raise ValueError(f"Session not found: {session_id}")
        session = self.sessions[session_id]
        async with session.lock:
            try:
                return await asyncio.to_thread(self._execute_sync, session, command, wait_ms)
            except RuntimeError:
                self._drop_session(session_id)
                raise

    def list_sessions(self) -> list[dict]:
        dead = [sid for sid, s in self.sessions.items() if s.process.poll() is not None]
        for sid in dead:
            self._drop_session(sid)
        return [session.to_dict() for session in self.sessions.values()]

    def _find_reusable_session(self, host: str, port: int) -> PuttySession | None:
        dead = [sid for sid, s in self.sessions.items() if s.process.poll() is not None]
        for sid in dead:
            self._drop_session(sid)
        for session in self.sessions.values():
            if session.host == host and session.port == port:
                return session
        return None

    async def disconnect(self, session_id: str) -> bool:
        if session_id not in self.sessions:
            raise ValueError(f"Session not found: {session_id}")
        session = self.sessions[session_id]
        async with session.lock:
            _trace(
                "session_detached "
                f"sessionId={session.session_id} host={session.host}:{session.port} "
                f"windowTitle={session.window_title} pid={session.process.pid}"
            )
        self._drop_session(session_id)
        return True

    def _drop_session(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)


session_manager = PuttySessionManager()


@mcp.tool()
async def telnet_connect(
    host: str,
    port: int,
    timeout: int = 5000,
    username: str | None = None,
    password: str | None = None,
) -> str:
    """Connect to a Huawei eNSP device through a visible PuTTY Telnet window."""
    _trace(
        "telnet_connect request "
        f"host={host} port={port} timeout={timeout} "
        f"username={'<provided>' if username else '<none>'} "
        f"password={_mask_secret(password)}"
    )
    try:
        session, pagination_disabled, reused = await session_manager.connect(
            host,
            port,
            timeout,
            username=username,
            password=password,
        )
        _trace(
            "telnet_connect success "
            f"sessionId={session.session_id} host={session.host}:{session.port} "
            f"prompt={session.prompt} mode={session.mode} pid={session.process.pid}"
        )
        return json.dumps(
            {
                "success": True,
                "sessionId": session.session_id,
                "host": session.host,
                "port": session.port,
                "devicePrompt": session.prompt,
                "deviceMode": session.mode,
                "paginationDisabled": pagination_disabled,
                "windowTitle": session.window_title,
                "pid": session.process.pid,
                "sessionLog": str(session.log_path),
                "reused": reused,
                "message": "Connected to Huawei eNSP device successfully.",
            },
            ensure_ascii=False,
        )
    except ConnectionError as exc:
        _trace(f"telnet_connect failed host={host}:{port} error={exc}")
        return json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False)
    except Exception as exc:
        _trace(f"telnet_connect unexpected_error host={host}:{port} error={exc}")
        return json.dumps({"success": False, "error": f"Unexpected connection error: {exc}"}, ensure_ascii=False)


@mcp.tool()
async def telnet_execute(session_id: str, command: str, wait_ms: int = 2000) -> str:
    """Execute a Huawei eNSP CLI command in an existing visible PuTTY session."""
    try:
        output, prompt, mode = await session_manager.execute(session_id, command, wait_ms)
        return json.dumps(
            {
                "success": True,
                "output": output,
                "devicePrompt": prompt,
                "deviceMode": mode,
            },
            ensure_ascii=False,
        )
    except ValueError as exc:
        return json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False)
    except RuntimeError as exc:
        return json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"success": False, "error": f"Unexpected execution error: {exc}"}, ensure_ascii=False)


@mcp.tool()
def telnet_list_sessions() -> str:
    """List all active Huawei eNSP Telnet PuTTY sessions."""
    return json.dumps(
        {
            "success": True,
            "sessions": session_manager.list_sessions(),
            "count": len(session_manager.sessions),
            "systemPrompt": build_system_prompt(),
        },
        ensure_ascii=False,
    )


@mcp.tool()
async def telnet_disconnect(session_id: str) -> str:
    """Close a visible PuTTY Telnet session."""
    try:
        await session_manager.disconnect(session_id)
        return json.dumps(
            {
                "success": True,
                "sessionId": session_id,
                "message": "Session disconnected successfully.",
            },
            ensure_ascii=False,
        )
    except ValueError as exc:
        return json.dumps({"success": False, "error": str(exc)}, ensure_ascii=False)


def main() -> None:
    _trace(f"server_start puttyExe={PUTTY_EXE} puttyLogDir={PUTTY_LOG_DIR}")
    mcp.run()


if __name__ == "__main__":
    main()
