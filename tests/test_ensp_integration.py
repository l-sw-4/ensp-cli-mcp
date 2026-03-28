"""Integration example for a real Huawei eNSP device.

Usage example in PowerShell:

$env:ENSP_HOST = "192.168.56.10"
$env:ENSP_PORT = "23"
$env:ENSP_USERNAME = "admin"
$env:ENSP_PASSWORD = "Huawei@123"
python tests/test_ensp_integration.py

Prerequisites:
- The local computer must be able to reach the device IP through an eNSP Cloud binding.
- The device must have Telnet enabled and accept the current host connection.
- If the device prompts for Username/Password, set ENSP_USERNAME and ENSP_PASSWORD.
"""

from __future__ import annotations

import asyncio
import json
import os

from server import session_manager


async def main() -> int:
    host = os.getenv("ENSP_HOST")
    port = int(os.getenv("ENSP_PORT", "23"))
    username = os.getenv("ENSP_USERNAME")
    password = os.getenv("ENSP_PASSWORD")

    if not host:
        print("Set ENSP_HOST before running this integration test.")
        return 1

    session, pagination_disabled = await session_manager.connect(
        host,
        port,
        timeout=5000,
        username=username,
        password=password,
    )
    print(json.dumps(
        {
            "step": "connect",
            "sessionId": session.session_id,
            "devicePrompt": session.prompt,
            "deviceMode": session.mode,
            "paginationDisabled": pagination_disabled,
        },
        ensure_ascii=False,
        indent=2,
    ))

    display_output, prompt, mode = await session_manager.execute(
        session.session_id,
        "display version",
        wait_ms=4000,
    )
    print(json.dumps(
        {
            "step": "display version",
            "devicePrompt": prompt,
            "deviceMode": mode,
            "outputPreview": display_output[:500],
        },
        ensure_ascii=False,
        indent=2,
    ))

    _, prompt, mode = await session_manager.execute(session.session_id, "system-view", wait_ms=3000)
    print(json.dumps(
        {
            "step": "system-view",
            "devicePrompt": prompt,
            "deviceMode": mode,
        },
        ensure_ascii=False,
        indent=2,
    ))

    current_output, prompt, mode = await session_manager.execute(
        session.session_id,
        "display current-configuration interface GigabitEthernet0/0/0",
        wait_ms=12000,
    )
    print(json.dumps(
        {
            "step": "display current-configuration interface GigabitEthernet0/0/0",
            "devicePrompt": prompt,
            "deviceMode": mode,
            "outputPreview": current_output[:500],
        },
        ensure_ascii=False,
        indent=2,
    ))

    _, prompt, mode = await session_manager.execute(session.session_id, "quit", wait_ms=3000)
    print(json.dumps(
        {
            "step": "quit",
            "devicePrompt": prompt,
            "deviceMode": mode,
        },
        ensure_ascii=False,
        indent=2,
    ))

    await session_manager.disconnect(session.session_id)
    print(json.dumps(
        {
            "step": "disconnect",
            "sessionId": session.session_id,
            "success": True,
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
